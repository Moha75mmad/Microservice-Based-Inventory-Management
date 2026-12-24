# Build stage
FROM node:16 AS build

WORKDIR /app

# Copy package.json and install the dependencies
COPY package.json ./
RUN npm install

# Copy the whole project and build it
COPY . .
RUN npm run build

# Test stage (built only with --target test)
FROM build AS test
ENV CI=true
CMD ["npm", "test"]

# Run stage
FROM nginx:alpine

# Copy the build output to the nginx public folder
COPY --from=build /app/build /usr/share/nginx/html

# Nginx port
EXPOSE 5007

# Start Nginx
CMD ["nginx", "-g", "daemon off;"]