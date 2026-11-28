-- Runs once, when the database volume is first created.
-- A separate database for automated tests, so tests never touch development data.
CREATE DATABASE medidesk_test;
