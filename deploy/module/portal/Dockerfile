FROM node:24-bookworm-slim AS dependencies
WORKDIR /portal
COPY package.json package-lock.json ./
RUN npm ci --omit=dev

FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html portal.js portal.css /usr/share/nginx/html/
COPY --from=dependencies /portal/node_modules/keycloak-js/lib/keycloak.js /portal/node_modules/keycloak-js/lib/deprecations.js /portal/node_modules/keycloak-js/lib/keycloak-dpop.js /usr/share/nginx/html/
COPY --from=dependencies /portal/node_modules/keycloak-js/LICENSE.txt /usr/share/nginx/html/licenses/keycloak-js.txt
