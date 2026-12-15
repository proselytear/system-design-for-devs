#!/bin/sh
# Два генератора берутся из каталога target/bin либо из указанных переменных.
set -eu
cd "$(dirname "$0")"
bin="$PWD/target/bin"
mkdir -p "$bin"
if [ -z "${PROTOC-}" ] || [ -z "${GRPC_JAVA-}" ]; then
    case "$(uname -s)" in
        Linux) os=linux ;;
        Darwin) os=osx ;;
        *) echo "Укажите пути PROTOC и GRPC_JAVA" >&2; exit 1 ;;
    esac
    case "$(uname -m)" in
        x86_64) arch=x86_64 ;;
        aarch64|arm64) arch=aarch_64 ;;
        *) echo "Укажите пути PROTOC и GRPC_JAVA" >&2; exit 1 ;;
    esac
    fetch_tool() {
        mvn -B -ntp org.apache.maven.plugins:maven-dependency-plugin:3.9.0:copy \
            "-Dartifact=$1:$2:$3:exe:$os-$arch" "-DoutputDirectory=$bin"
    }
    fetch_tool com.google.protobuf protoc 4.28.3
    fetch_tool io.grpc protoc-gen-grpc-java 1.68.1
    PROTOC="$bin/protoc-4.28.3-$os-$arch.exe"
    GRPC_JAVA="$bin/protoc-gen-grpc-java-1.68.1-$os-$arch.exe"
    chmod u+x "$PROTOC" "$GRPC_JAVA"
fi
"$PROTOC" --version
generate_source() {
    "$PROTOC" "--plugin=protoc-gen-grpc-java=$GRPC_JAVA" \
        "--proto_path=src/main/proto/$1" --java_out=src/main/java \
        --grpc-java_out=src/main/java "$2"
}
# Версии объявляют одинаковые полные имена сервисов. Компилируем их раздельно.
generate_source v1 inventory.proto
generate_source v2 inventory.proto
generate_source snippets calc.proto
generate_source snippets greeting.proto
