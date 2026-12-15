"""Полный локальный прогон. Не обращается к Docker Engine, кластеру и провайдеру."""
import argparse
import concurrent.futures
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / ".verify"
sys.path.insert(0, str(TOOLS / "py"))
SCHEMAS = Path(os.environ.get("SCHEMAS", str(TOOLS / "schemas"))).resolve()
ENV = dict(os.environ, PATH=str(TOOLS) + os.pathsep + os.environ["PATH"],
           DOCKER_HOST="unix:///dev/null/no-engine.sock", KUBECONFIG=os.devnull,
           PYTHONDONTWRITEBYTECODE="1")
for key in ("DOCKER_CONTEXT", "COMPOSE_FILE", "COMPOSE_PROFILES", "PGHOST", "PGDATA"):
    ENV.pop(key, None)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def call(*args, text=None, reject=None, extra=None, cwd=ROOT, timeout=40):
    command = [str(x) for x in args]
    result = sp.run(command, cwd=cwd, input=text, capture_output=True, text=True,
                    env={**ENV, **(extra or {})}, timeout=timeout)
    if reject is not None:
        check(result.returncode and reject.lower() in (result.stdout + result.stderr).lower(),
              ("Не подтверждён ожидаемый отказ", command[0], reject, result.stdout, result.stderr))
        return ""
    check(result.returncode == 0, (command[0], result.stdout, result.stderr))
    return result.stdout.strip()


def yaml(text):
    # Значения передаются через stdin. При отсутствии PyYAML достаточно Ruby c Psych.
    try:
        from yaml import safe_load
    except ImportError:
        return json.loads(call("ruby", "-ryaml", "-rjson", "-e",
                               "puts JSON.generate(YAML.safe_load(STDIN.read))", text=text))
    return safe_load(text)


def write(tmp, filename, content):
    path = tmp / filename
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    return path


def probe(tmp):
    print(call("javac", "-version"))
    call("javac", "--release", "17", "-Xlint:all", "-Werror", "-d", tmp, "OrdersProbe.java")
    cmd = ["java", "-cp", str(tmp), "OrdersProbe"]
    call(*cmd, extra={"PORT": "65536"}, reject="IllegalArgumentException: PORT")
    env = dict(ENV, PORT="0", BIND="127.0.0.1", STARTUP_MS="1800", WORK_MS="3500")
    with sp.Popen(cmd, cwd=ROOT, env=env, stdout=sp.PIPE, stderr=sp.STDOUT, text=True) as server:
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            def line():
                return pool.submit(server.stdout.readline).result(timeout=10).strip()

            def request(path, expected, method="GET"):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
                try:
                    connection.request(method, path)
                    response = connection.getresponse()
                    body = response.read().decode()
                    check(response.status == expected, (method, path, expected, response.status, body))
                    return body
                finally:
                    connection.close()

            try:
                first = line()
                check(first.startswith("LISTEN "), first + (" " + server.stdout.read() if server.poll() is not None else ""))
                port = int(first.split()[1])
                request("/live", 200)
                request("/ready", 503)
                request("/demo", 503)
                check(line() == "READY", "После запуска ожидается READY")
                request("/ready", 200)
                request("/missing", 404)
                request("/demo", 405, "POST")
                metrics = request("/metrics", 200)
                check("orders_demo_ready 1\n" in metrics, metrics)
                call("promtool", "check", "metrics", text=metrics)
                future = pool.submit(request, "/demo", 200)
                check(line() == "ACCEPTED", "Нет начатого запроса")
                server.send_signal(signal.SIGTERM)
                check(line() == "DRAINING", "Не началась остановка")
                request("/ready", 503)
                request("/live", 200)
                request("/demo", 503)
                check("orders_demo_ready 0\n" in request("/metrics", 200), "Новая работа всё ещё разрешена")
                check(future.result(timeout=8).strip() == "done", "Начатый запрос оборвался")
                check(line() == "COMPLETED" and line() == "STOPPED", "Неверный порядок остановки")
                server.wait(timeout=5)
            finally:
                if server.poll() is None:
                    server.kill()
                    server.wait()
    print("PASS Java 17 API, loopback, /live 200, /ready 503/200/503, 404, 405, отказ на новый запрос")
    print("PASS SIGTERM после ACCEPTED, начатый ответ 200 до STOPPED, метрики сервиса приняты promtool")


def prom(tmp, data):
    print(call("promtool", "--version").splitlines()[0])
    metrics = call(sys.executable, "-B", "sli.py")
    check(len([line for line in metrics.splitlines() if not line.startswith("#")]) == 24, "Ожидаются 24 серии")
    call("promtool", "check", "metrics", text=metrics + "\n")
    call("promtool", "check", "metrics", text="orders_demo_ready invalid\n", reject="expected float")
    summary = call("promtool", "check", "rules", "orders.rules.yml")
    print(summary)
    print(call("promtool", "test", "rules", "budget.test.yml", "burn.test.yml"))
    rules = yaml(data["76.47"])
    names = {"08.20": ["p95"], "60.70": ["lag_fraction", "projector_stuck"], "75.33": ["http_5xx", "p99"]}
    group = {"name": "lecture-blocks", "rules": []}
    for key, records in names.items():
        queries = data[key].strip().split("\n\n")
        check(len(queries) == len(records), key)
        for record, expression in zip(records, queries):
            group["rules"].append({"record": "lecture:" + record, "expr": expression})
    rules["groups"].append(group)
    write(tmp, "lecture.rules.yml", json.dumps(rules, ensure_ascii=False))
    shutil.copyfile(ROOT / "lecture.test.yml", tmp / "lecture.test.yml")
    print(call("promtool", "check", "rules", "lecture.rules.yml", cwd=tmp))
    print(call("promtool", "test", "rules", "lecture.test.yml", cwd=tmp))
    print("PASS SLI и шесть целей, PromQL 08.20, 60.70, 75.33, 76.47, отказ на испорченную метрику")


def compose(file, **kwargs):
    return call("docker", "compose", "--env-file", os.devnull, "-p", "ordersprobe",
                "-f", file, "config", "--format", "json", **kwargs)


def deployment_pair(deployment, service):
    spec = deployment["spec"]
    labels = spec["template"]["metadata"]["labels"]
    targets = service["spec"]["selector"]
    check(targets == spec["selector"]["matchLabels"] == labels, "Разные селекторы")
    container = spec["template"]["spec"]["containers"][0]
    port = container["ports"][0]
    check(service["spec"]["ports"][0]["targetPort"] in (port.get("name"), port["containerPort"]),
          "Ошибочный targetPort")
    check(container["livenessProbe"]["httpGet"]["path"] != container["readinessProbe"]["httpGet"]["path"],
          "Одна проверка для двух задач")
    return container


def configs(tmp, data):
    print("kubeconform", call("kubeconform", "-v"))
    print(call("docker", "compose", "version"))
    print(call("hadolint", "-v"))
    call("hadolint", "Dockerfile")
    call("hadolint", write(tmp, "Dockerfile", data["63.38"]))
    call("hadolint", write(tmp, "broken.Dockerfile", "FRM invalid"), reject="unexpected")
    local = json.loads(compose("compose.yaml"))["services"]["orders-probe"]
    cell = write(tmp, "compose.yaml", data["63.55"])
    stack = json.loads(compose(cell, extra={"DB_PASSWORD": "local-check"}))["services"]
    check(set(stack) == {"app", "db", "redis"}, "Compose 63.55")
    compose(cell, extra={"DB_PASSWORD": ""}, reject="DB_PASSWORD")
    deployment, service = (yaml((ROOT / f).read_text()) for f in ("deployment.yaml", "service.yaml"))
    container = deployment_pair(deployment, service)
    check(local["image"] == container["image"] and local["ports"][0]["target"] == 8080, "Образ или порт")
    check(container["readinessProbe"]["httpGet"] == {"path": "/ready", "port": "http"}, "readiness")
    check(container["livenessProbe"]["httpGet"] == {"path": "/live", "port": "http"}, "liveness")
    deployment_pair(yaml(data["63.78"]), yaml(data["63.81"]))
    kcmd = ["kubeconform", "-strict", "-summary", "-kubernetes-version", "1.32.0",
            "-schema-location", str(SCHEMAS / "{{.ResourceKind}}{{.KindSuffix}}.json")]
    manifests = [write(tmp, key + ".yaml", data[key]) for key in
                 ("63.78", "63.81", "63.84", "63.87", "63.90", "72.77", "77.92")]
    print(call(*kcmd, "deployment.yaml", "service.yaml", *manifests))
    broken = data["77.92"].replace("replicas: 12", "replicas: broken")
    call(*kcmd, write(tmp, "bad.yaml", broken), reject="invalid")
    dest, route = (yaml(part) for part in data["64.47"].split("---"))
    targets = route["spec"]["http"][0]["route"]
    check([entry["weight"] for entry in targets] == [75, 25], "Веса маршрута")
    check({t["destination"]["subset"] for t in targets} ==
          {x["name"] for x in dest["spec"]["subsets"]}, "Группы маршрута")
    check(all(t["destination"]["host"] == dest["spec"]["host"] for t in targets), "Host")
    for key in ("63.41", "63.44", "63.59", "65.99", "66.68"):
        call("sh", "-n", text=data[key] + "\n")
    print("PASS Dockerfile, Compose, Deployment/Service, 64.47 и синтаксис команд")
    print("PASS обнаружены опечатка FRM, пустой DB_PASSWORD и строка вместо числового replicas")


def supplements(tmp, data):
    import jsonschema
    jwt = yaml(data["70.68"])["spring"]["security"]["oauth2"]["resourceserver"]["jwt"]
    check(jwt["issuer-uri"] == "https://auth.example.com" and jwt["audiences"] == "orders-api", "70.68")
    policy = yaml(data["72.77"])["spec"]["ingress"][0]
    check(policy["ports"] == [{"port": 8443, "protocol": "TCP"}], "72.77")
    check({x["podSelector"]["matchLabels"]["app"] for x in policy["from"]} == {"orders", "api-gateway"},
          "Селекторы NetworkPolicy")
    asyncapi = yaml(data["82.87"])
    schema = json.loads((SCHEMAS / "asyncapi.json").read_text(encoding="utf-8"))
    jsonschema.Draft7Validator(schema).validate(asyncapi)
    event = json.loads(data["82.32"])
    message = asyncapi["components"]["messages"]["OrderPaid"]
    check(message["name"] == event["type"], "Тип OrderPaid")
    validator = jsonschema.Draft7Validator(message["payload"])
    validator.validate(event["data"])
    check(not validator.is_valid(event), "Проверка должна отличить конверт от данных")
    print("PASS 70.68 YAML, 72.77 ingress, 82.87 AsyncAPI 3.0.0, data 82.32, отклонён полный конверт")
    workflow = data["63.105"] + "\n" + data["63.109"]
    print("actionlint", call("actionlint", "--version").splitlines()[0])
    call("actionlint", write(tmp, "actions.yaml", workflow))
    print(call("haproxy", "-v").splitlines()[0])
    defaults = """defaults
    mode http
    timeout connect 3s
    timeout client 5s
    timeout server 5s
frontend local_test
    bind 127.0.0.1:18181
    default_backend app_cluster
"""
    call("haproxy", "-c", "-f", write(tmp, "haproxy.cfg", defaults + data["66.84"]))
    print(call("otelcol-contrib", "--version"))
    call("otelcol-contrib", "validate", "--config=file:" + str(write(tmp, "collector.yaml", data["75.70"])))
    log = json.loads(data["75.42"])
    check(f'00-{log["trace_id"]}-{log["span_id"]}-01' in data["75.53"], "Связь журналов")
    check(re.fullmatch(r"[a-f0-9]{32}", log["trace_id"]) and re.fullmatch(r"[a-f0-9]{16}", log["span_id"]),
          "Длины идентификаторов")
    resilience = yaml(data["77.97"])["resilience4j"]
    properties = {name: v["instances"]["payments"] for name, v in resilience.items()}
    check(properties["retry"]["maxAttempts"] == 2 and properties["timelimiter"]["timeoutDuration"] == "800ms"
          and properties["bulkhead"]["maxConcurrentCalls"] == 40, "Параметры сверки")
    print(call("postgres", "--version"))
    write(tmp, "postgresql.conf", data["78.89"])
    write(tmp, "postgresql.auto.conf", "")
    for key, value in (("restore_command", "wal-g wal-fetch %f %p"),
                       ("recovery_target_time", "2026-11-29 14:31:00+03"), ("recovery_target_action", "pause")):
        check(call("postgres", "-D", tmp, "-C", key) == value, key)
    print("PASS actionlint, HAProxy -c, OTel validate, traceparent, YAML Resilience4j и postgres -C")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("parts", nargs="*", help="probe, configs, prom, supplements, watermark. По умолчанию все")
    args = cli.parse_args()
    parts = args.parts or ["probe", "configs", "prom", "supplements", "watermark"]
    data = json.loads((ROOT / "lesson_examples.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        tmp = Path(folder)
        for part in parts:
            if part == "probe":
                probe(tmp)
            elif part == "watermark":
                print(call(sys.executable, "-B", "watermark.py"))
            else:
                check(part in ("configs", "prom", "supplements"), f"Неизвестная проверка {part}")
                {"configs": configs, "prom": prom, "supplements": supplements}[part](tmp, data)
    print("PASS " + ", ".join(parts))
