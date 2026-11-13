#!/usr/bin/env node
"use strict";

const { spawn } = require("child_process");
const path = require("path");

const script = path.join(__dirname, "digidev");
const child = spawn("python3", [script, ...process.argv.slice(2)], { stdio: "inherit" });

child.on("error", (error) => {
  if (error.code === "ENOENT") {
    process.stderr.write("digidev needs python3 (Python 3.11 or newer) on PATH.\n");
  } else {
    process.stderr.write(`${error.message}\n`);
  }
  process.exit(1);
});

child.on("exit", (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
    return;
  }
  process.exit(code === null ? 1 : code);
});
