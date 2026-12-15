FROM eclipse-temurin:21-jdk-jammy AS compile
WORKDIR /src
COPY OrdersProbe.java .
RUN javac --release 17 -d /classes OrdersProbe.java

FROM eclipse-temurin:21-jre-jammy
WORKDIR /srv
COPY --from=compile /classes/ ./
ENV BIND=0.0.0.0 PORT=8080
USER 10001:10001
EXPOSE 8080
STOPSIGNAL SIGTERM
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=60.0", "OrdersProbe"]
