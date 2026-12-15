# CelerisBridge platform server. Built from platform/server as the context, so
# the client and the test fixtures outside this folder never enter the image.
FROM node:22-slim

ENV NODE_ENV=production \
    NPM_CONFIG_UPDATE_NOTIFIER=false \
    NPM_CONFIG_FUND=false

WORKDIR /srv

COPY package.json package-lock.json ./
RUN npm ci --omit=dev

COPY src src

# `npm start` passes --env-file=.env, which does not exist here: the settings
# come from platform.env via compose's env_file.
USER node

EXPOSE 5300

CMD ["node", "src/server.js"]
