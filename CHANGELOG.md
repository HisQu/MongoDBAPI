# Changelog

All notable changes to `MongoDBAPI` will be documented in this file.

## Contents

1. [[Unreleased]](#unreleased)
2. [[1.0.2] - 2026-07-28](#102---2026-07-28)

## [Unreleased]

## [1.0.2] - 2026-07-28

### 🔒 Security

- Removed MongoDB connection URIs and provider exception messages from database
  connection logs and public runtime errors. Applications using credentialed
  `MONGO_URI` values no longer expose those credentials during module import,
  connection attempts, or connection failures.
