ARG KEYCLOAK_VERSION=26.8.3
FROM quay.io/keycloak/keycloak:${KEYCLOAK_VERSION}
COPY --chown=1000:0 brainrot-realm.json /opt/keycloak/data/import/brainrot-realm.json
COPY --chown=1000:0 themes/studio/ /opt/keycloak/themes/studio/
RUN mkdir -p /opt/keycloak/data/h2
