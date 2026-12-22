"use strict";
const {solve, observe} = require("../docs/model.js");
const fs = require("node:fs");
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
const result = cases.map(args => {
  const {choice, adaptive, chosen, low, high, request, bestFixed} = solve(...args);
  const paths = Array.from({length: 8}, (_, w) => {
    const observations = [];
    let node = observe(chosen, observations);
    while (node.state === "ASK") {
      observations.push(w & (1 << node.test) ? 1 : -1);
      node = observe(chosen, observations);
    }
    return [node.path, node.decision ?? null];
  });
  return {choice, score: adaptive.score, best: bestFixed.score, low, high, request, paths};
});
process.stdout.write(JSON.stringify(result));
