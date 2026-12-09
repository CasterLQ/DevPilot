FROM eclipse-temurin@sha256:432e54724c3e57d1846aeb886f4d339f3b0522931c4e64119c2797013b7cfc3c
WORKDIR /app
COPY --chmod=0644 devpilot-control-plane/target/devpilot-control-plane-0.1.0.jar app.jar
COPY --chmod=0644 deploy/docker/Healthcheck.java Healthcheck.java
USER 10001:10001
ENV JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=65 -XX:+ExitOnOutOfMemoryError"
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
