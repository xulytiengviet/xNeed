/* xNeed • Long Ngo • MIT
 * Exact three-test teaching model. All optimizations use integer weights.
 * This file also runs under Node so the website can be tested against Python.
 */
(function (root) {
  "use strict";
  const names = "ABC";
  const worlds = Array.from({length: 8}, (_, i) => i);
  const pass = (w, i) => Boolean(w & (1 << i));
  const vote = w => Number(pass(w, 0)) + Number(pass(w, 1)) + Number(pass(w, 2)) >= 2;

  // In a two-out-of-three decision, pick the first test and then one of
  // the other two for each branch. The third is needed only after a split.
  function build(first, prices, pct, fixed) {
    function branch(pos) {
      return [0, 1, 2].filter(i => i !== first).map(i => {
        const last = 3 - i - first;
        const disagree = pos ? 100 - pct[i] : pct[i];
        return {i, last, score: 100 * prices[i] + disagree * prices[last]};
      }).sort((a, b) => a.score - b.score || a.i - b.i);
    }
    const choose = options => fixed === undefined ? options[0] : options.find(t => t.i === fixed);
    const plus = choose(branch(true)), minus = choose(branch(false));
    const score = 10000 * prices[first] + pct[first] * plus.score + (100 - pct[first]) * minus.score;
    const costs = worlds.map(w => {
      const result = pass(w, first);
      const second = result ? plus : minus;
      return prices[first] + prices[second.i] + (pass(w, second.i) === result ? 0 : prices[second.last]);
    });
    return {first, plus, minus, score, costs};
  }

  function interval(delta, bounds, i = 0, w = 0) {
    if (i === 3) return [delta[w], delta[w]];
    const no = interval(delta, bounds, i + 1, w);
    const yes = interval(delta, bounds, i + 1, w | (1 << i));
    const combine = (q, j) => (100 - q) * no[j] + q * yes[j];
    return [Math.min(...bounds[i].map(q => combine(q, 0))),
            Math.max(...bounds[i].map(q => combine(q, 1)))];
  }

  function solve(prices, pct, budget, wide = false) {
    const valid = (a, low, high) => Array.isArray(a) && a.length === 3 &&
      a.every(x => Number.isInteger(x) && x >= low && x <= high);
    if (!valid(prices, 1, 8) || !valid(pct, 10, 90) ||
        !Number.isInteger(budget) || budget < 0 || budget > 24) {
      throw new RangeError("Invalid two-of-three example");
    }
    const bounds = pct.map((q, i) => wide && i ? [10, 90] :
      [Math.max(5, q - 10), Math.min(95, q + 10)]);
    const ids = [0, 1, 2];
    const cheaper = (a, b) => a.score - b.score || a.first - b.first || a.plus.i - b.plus.i;
    const adaptive = ids.map(i => build(i, prices, pct)).sort(cheaper)[0];
    const fixed = build(0, prices, pct, 1);
    const bestFixed = ids.flatMap(i => ids.filter(j => j !== i)
      .map(j => build(i, prices, pct, j))).sort(cheaper)[0];
    const delta = fixed.costs.map((cost, w) => cost - adaptive.costs[w]);
    const [low, high] = interval(delta, bounds).map(x => x / 1e6);
    const all = prices.reduce((sum, p) => sum + p, 0);
    // Any first two observations can disagree in this specific threshold rule.
    const choice = budget < all ? "HOLD" : low > 0 ? "ADAPTIVE" : "FIXED";
    const chosen = choice === "HOLD" ? null : choice === "FIXED" ? fixed : adaptive;
    const request = {table: worlds.map(w => +vote(w)), prices, positive_pct: pct,
                     budget, bounds, order: ids, version: "two-of-three/v1"};
    return {adaptive, fixed, bestFixed, all, low, high, choice, chosen, request};
  }

  function observe(policy, answers) {
    if (!policy) return {state: "HOLD", path: []};
    if (answers.length > 3 || !answers.every(v => v === 1 || v === -1)) {
      throw new RangeError("Supply at most three binary observations");
    }
    const path = [policy.first];
    if (answers.length) {
      const second = answers[0] === 1 ? policy.plus : policy.minus;
      path.push(second.i);
      if (answers.length > 1 && answers[1] !== answers[0]) path.push(second.last);
    }
    if (answers.length > path.length) throw new RangeError("Decision already known");
    if (answers.length === path.length) {
      return {state: "DONE", decision: Math.sign(answers.reduce((a, b) => a + b, 0)), path};
    }
    return {state: "ASK", test: path[answers.length], path};
  }

  const model = {names, solve, observe};
  if (typeof module !== "undefined" && module.exports) module.exports = model;
  else root.xNeed = model;
})(globalThis);
