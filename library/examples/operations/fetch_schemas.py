"""Получить семь схем с проверкой SHA-256. Нужен curl."""
import hashlib
from pathlib import Path
import subprocess as sp

K8S = "https://raw.githubusercontent.com/yannh/kubernetes-json-schema/master/v1.32.0-standalone-strict/"
ASYNCAPI = "https://raw.githubusercontent.com/asyncapi/spec-json-schemas/master/schemas/3.0.0.json"
SCHEMAS = {
    "deployment-apps-v1": "ff11051296e9b618c3a1b120ba34c41f1d39bee1fd925ab3dfe14dfcea7be4ed",
    "service-v1": "d0665dc279eef7a584ef5cfee1b07e0f00858677d8a78f81ac6c71dcaf6ef3d0",
    "persistentvolumeclaim-v1": "80c8a28ccf546b79da8efe17f91c4a70ab047b4ccbc68c3b8543aa92d30cc5af",
    "poddisruptionbudget-policy-v1": "9f72ca6ac7baa59ce19de22e9817b0ec91ae3f061343acd212c70c511a40e10b",
    "secret-v1": "de761ccb06bd1d2c641fb57397f61b68e7ff53a384f0817ce40e5ded8cee86f3",
    "networkpolicy-networking-v1": "68f66caa6cb28841e7ab6b2b1cf5ac56085d50730a3813e538dd9204529b5b04",
    "asyncapi": "1786a007ac00344a8f529e5a6fc5db786b0be6757e0b94a8b95a8a6a52b7fe9a",
}

if __name__ == "__main__":
    root = Path(__file__).resolve().parent / ".verify" / "schemas"
    root.mkdir(exist_ok=True, parents=True)
    for name, digest in SCHEMAS.items():
        path = root / (name + ".json")
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            print("OK", path.name)
            continue
        url = ASYNCAPI if name == "asyncapi" else K8S + path.name
        data = sp.check_output(["curl", "-fsSL", "--proto", "=https", "--max-time", "60", url])
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"Изменилась схема {url}. Проверьте источник и версию перед заменой.")
        path.write_bytes(data)
        print("OK", path.name)
