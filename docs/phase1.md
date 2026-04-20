Phase 1 – Application Layer Summary
-----------------------------------

High-level goal
---------------
In Phase 1, we built a small but production-ready Python Flask web service that will later be the target of intelligent auto-scaling. The app exposes health, status, and synthetic load-generation endpoints, and is packaged as a Docker image using a WSGI server (gunicorn) so it can run consistently across environments and on AWS EC2.

Application behavior
--------------------
1. Index endpoint ("/")
   - Returns a simple JSON payload with the application name, a "running" status, and the current environment (development or production).
   - This verifies that the service is up and that environment-based configuration is being loaded correctly.

2. Health endpoint ("/health")
   - Returns HTTP 200 and a JSON body {"status": "healthy"}.
   - This endpoint is designed for use by the Application Load Balancer (ALB) and the Auto Scaling Group (ASG) to determine if an EC2 instance is healthy and should receive traffic.

3. Load simulation endpoint ("/load")
   - Accepts an optional JSON body, for example: {"duration_seconds": 10, "workers": 4}.
   - Spawns a configurable number of worker threads that perform CPU-intensive math operations for the requested duration.
   - This intentionally increases CPU utilization so we can test and demonstrate auto-scaling policies and, later, machine-learning-based predictions of traffic and load.

Architecture and code organization
----------------------------------
1. Application factory (app/__init__.py)
   - Implements a create_app() function that:
     * Loads configuration from dedicated config classes (development or production).
     * Configures centralized, structured logging.
     * Registers HTTP routes via a Flask Blueprint.
     * Adds global error handlers for 404 and 500 errors.
   - Using the factory pattern is a best practice in production Flask applications because it makes the app easier to test and to deploy under WSGI servers like gunicorn.

2. Configuration (app/config.py)
   - Uses Python dataclasses to define clear configuration objects:
     * BaseConfig: common settings (app name, log level, environment, secrets, load defaults).
     * DevelopmentConfig and ProductionConfig: environment-specific overrides.
   - Reads environment variables such as APP_ENV, LOG_LEVEL, SECRET_KEY, LOAD_WORKERS, and LOAD_DURATION_SECONDS.
   - This approach avoids hardcoding environment-specific values and follows the 12-factor app principle of configuration via environment variables.

3. Logging (app/logging_config.py)
   - Configures structured, JSON-style logging using Python's logging.config.dictConfig.
   - Logs are written to stdout so that container runtimes and AWS services (e.g., CloudWatch Logs) can easily collect them.
   - Reduces noisy framework logs (like werkzeug) in production, focusing on application-level events and metrics.

4. Routes and load simulation (app/routes.py)
   - Defines three endpoints:
     * "/" for index/status.
     * "/health" for health checks.
     * "/load" for CPU load simulation.
   - Uses a Flask Blueprint for modular organization.
   - Implements a helper function that runs a CPU-intensive loop, executed in a ThreadPoolExecutor to simulate realistic concurrent load.
   - Logs each incoming request and the outcome (parameters, elapsed time) using the structured logging system.

5. WSGI entrypoint (wsgi.py)
   - Creates the Flask application using the create_app() factory.
   - Supports:
     * Local development by running "python wsgi.py".
     * Production-grade serving when invoked by gunicorn as "wsgi:app".

Packaging and containerization
------------------------------
1. Dependencies (requirements.txt)
   - Pins core dependencies:
     * flask (the web framework).
     * gunicorn (the WSGI HTTP server used in production).
   - Pinning versions helps ensure reproducible deployments across development, staging, and production.

2. Docker image (Dockerfile)
   - Uses python:3.11-slim as a small and secure base image.
   - Installs Python dependencies from requirements.txt.
   - Copies the application code into /app and sets it as the working directory.
   - Creates and switches to a non-root user (appuser), which is a security best practice.
   - Exposes port 8000 and starts gunicorn with:
     * Multiple worker processes.
     * gthread worker class to handle concurrent requests efficiently.
   - This makes the service portable and ready to run on EC2 instances (or other container platforms) in a consistent way.

Production-readiness characteristics
------------------------------------
- Clean separation of concerns:
  * Application logic is under "app/".
  * WSGI entrypoint is in "wsgi.py".
  * Infrastructure and Terraform code will be added separately in later phases.

- Environment-driven configuration:
  * All environment-specific behavior is controlled via environment variables (APP_ENV, LOG_LEVEL, SECRET_KEY, etc.).
  * This aligns with cloud-native and 12-factor practices and makes it easy to deploy the same image into different AWS environments.

- Structured logging:
  * Logs are JSON-like, making them easy to parse and index in centralized logging systems such as AWS CloudWatch Logs, ELK, or Datadog.
  * Rich context (level, timestamp, module, function, line number) supports debugging and observability.

- Health and load endpoints:
  * "/health" is tailored for health checks from load balancers and auto scaling groups.
  * "/load" is specifically designed to generate controllable CPU load so we can later:
    - Trigger CloudWatch alarms.
    - Validate scaling policies.
    - Collect real metrics to train machine learning models for proactive scaling.

- Containerized deployment:
  * The Dockerfile runs the app using gunicorn and a non-root user, which is a standard pattern for production web services.
  * The container exposes port 8000 and follows best practices, enabling straightforward deployment to AWS EC2 (and potentially ECS or EKS later).

How Phase 1 fits into the overall project
-----------------------------------------
Phase 1 establishes the core web workload that the rest of the project will manage and optimize. In later phases we will:
- Provision AWS infrastructure (EC2, ALB, ASG) around this service.
- Collect and monitor CPU, memory, and network metrics.
- Export metrics to S3 and build machine learning models to predict traffic and load.
- Implement an intelligent scaling engine that uses predictions to proactively adjust capacity.
By making the application layer production-ready from the start, we ensure that the subsequent infrastructure, monitoring, and ML components are built on a realistic, cloud-friendly foundation.

