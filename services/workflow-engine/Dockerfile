# Workflow execution engine — Temporal worker + poll-source poller, one jar.
# REPKATE_ROLE picks which half starts, so engine and poller are the same image.

# ── build ─────────────────────────────────────────────────────────────────────
FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /build
# Dependencies resolve in their own layer, re-run only when the pom changes.
COPY pom.xml ./
RUN mvn -B -q dependency:go-offline
COPY src ./src
RUN mvn -B -q package -DskipTests

# ── runtime ───────────────────────────────────────────────────────────────────
FROM eclipse-temurin:21-jre AS runtime
WORKDIR /app

# curl is not in the base image and the probe below needs it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

# MaxRAMPercentage: containers get a cgroup limit, not the host's RAM.
ENV SPRING_PROFILES_ACTIVE=prod \
    HEALTH_PORT=8080 \
    JAVA_OPTS="-XX:MaxRAMPercentage=75.0 -XX:+ExitOnOutOfMemoryError"

COPY --from=build /build/target/*.jar app.jar

RUN useradd --system --uid 10001 engine
USER engine

EXPOSE 8080

# /ready, not /health: the latter answers 200 even when neither role came up.
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${HEALTH_PORT}/ready" || exit 1

# exec so the JVM is PID 1 and gets SIGTERM directly — Temporal workers drain
# in-flight activities on shutdown instead of abandoning them.
ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /app/app.jar"]
