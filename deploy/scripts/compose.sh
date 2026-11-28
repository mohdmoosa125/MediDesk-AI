#!/bin/sh
# Run docker compose for the production stack with the right project, file and env file.
#   deploy/scripts/compose.sh up -d --build
#   deploy/scripts/compose.sh ps
#   deploy/scripts/compose.sh logs -f api
. "$(dirname "$0")/_common.sh"
require_env_file
dc "$@"
