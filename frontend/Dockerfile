# Tests for the plain functions in public/logic.js (see README).
FROM node:22-alpine AS test
WORKDIR /app
COPY public ./public
COPY tests ./tests
CMD ["node", "--test"]

FROM nginx:1.30-alpine

# The official image fills in ${BACKEND_URL} when the container starts.
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY public/ /usr/share/nginx/html/
