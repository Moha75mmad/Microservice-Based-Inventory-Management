-- Like deployment-postgres.yaml: every service has its own database and user
CREATE ROLE inventory LOGIN PASSWORD 'password';
CREATE ROLE orders LOGIN PASSWORD 'password';
CREATE ROLE transactions LOGIN PASSWORD 'password';
CREATE DATABASE inventory OWNER inventory;
CREATE DATABASE orders OWNER orders;
CREATE DATABASE transactions OWNER transactions;
