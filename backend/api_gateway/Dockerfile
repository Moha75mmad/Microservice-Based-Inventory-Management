FROM nginx:alpine

# The values in this template are filled in from environment variables at startup
COPY default.conf.template /etc/nginx/templates/default.conf.template

# Puts the address of the cluster DNS in NGINX_LOCAL_RESOLVERS
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
ENV POD_NAMESPACE=default

EXPOSE 8080
