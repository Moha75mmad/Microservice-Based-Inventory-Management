// Like deployment-mongo.yaml: every service has its own database and user
for (const name of ["alerts", "collector", "stream"]) {
  db.getSiblingDB("admin").createUser({ user: name, pwd: "password", roles: [{ role: "readWrite", db: name }] });
}
