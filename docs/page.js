"use strict";

(() => {
  const $ = id => document.getElementById(id);
  const {solve, observe, names} = window.xNeed;
  const prices = [1, 2, 3], rates = [50, 90, 10];
  const example = solve(prices, rates, 6);
  const answers = [];

  function trace() {
    const node = observe(example.chosen, answers);
    const done = node.state === "DONE";
    const route = answers.slice(0, 2).map(x => x > 0 ? "p" : "n").join("");
    const spent = node.path.slice(0, answers.length).reduce((n, i) => n + prices[i], 0);
    $("meter").textContent = spent + " / 6 credits";
    $("prompt").textContent = done
      ? (node.decision > 0 ? "Accept the record" : "Reject the record")
      : "What did " + names[node.test] + " return?";
    const steps = answers.map((v, j) => names[node.path[j]] + (v === 1 ? " passed" : " failed"));
    $("path").textContent = steps.length ? steps.join(" · ") : "Choose a result to trace a path.";
    $("fail").hidden = $("pass").hidden = done;
    $("replay").textContent = done ? "↺ Replay" : "↺";
    for (const key of ["", "p", "n", "pp", "pn", "np", "nn"]) {
      const dot = $("node-" + (key || "root"));
      const onPath = route.startsWith(key);
      dot.classList.toggle("current", !done && key === route);
      dot.classList.toggle("visited", onPath && (done || key !== route));
      dot.classList.toggle("dim", !onPath && !key.startsWith(route));
      if (key) {
        const edge = $("edge-" + key);
        edge.classList.toggle("on", onPath);
        edge.classList.toggle("dim", !onPath && !key.startsWith(route));
      }
    }
    if (done) $("replay").focus({preventScroll: true});
  }
  $("pass").onclick = () => { answers.push(1); trace(); };
  $("fail").onclick = () => { answers.push(-1); trace(); };
  $("replay").onclick = () => {
    answers.length = 0;
    trace();
    $("fail").focus({preventScroll: true});
  };
  trace();

  function slider(id, label, min, max, step, value) {
    const wrap = document.createElement("div");
    wrap.className = "slider";
    const control = document.createElement("input");
    Object.assign(control, {id, type: "range", min, max, step, value});
    control.setAttribute("aria-label", label);
    const out = document.createElement("output");
    out.id = id + "-value";
    out.setAttribute("for", id);
    wrap.append(control, out);
    return wrap;
  }
  for (let i = 0; i < 3; i++) {
    const row = document.createElement("div");
    row.className = "input-row";
    const title = document.createElement("b");
    title.textContent = names[i];
    row.append(title,
      slider("price" + i, "Price of " + names[i] + " in credits", 1, 8, 1, prices[i]),
      slider("rate" + i, "Pass rate of " + names[i] + " in percent", 10, 90, 5, rates[i]));
    $("controls").append(row);
  }

  const format = value => value.toFixed(2);
  const sign = value => (value < 0 ? "−" : value > 0 ? "+" : "") + format(Math.abs(value));
  function bar(label, value, max, highlight) {
    const head = document.createElement("div");
    head.className = "bar-top";
    const caption = document.createElement("span");
    caption.textContent = label;
    const amount = document.createElement("b");
    amount.textContent = format(value);
    head.append(caption, amount);
    const rail = document.createElement("div");
    rail.className = "rail";
    const fill = document.createElement("span");
    if (highlight) fill.className = "candidate";
    fill.style.width = (100 * value / max) + "%";
    rail.append(fill);
    $("bars").append(head, rail);
  }

  function showLab() {
    function value(id, unit = "") {
      const n = Number($(id).value);
      $(id + "-value").textContent = n + unit;
      return n;
    }
    const c = [0, 1, 2].map(i => value("price" + i));
    const p = [0, 1, 2].map(i => value("rate" + i, "%"));
    const budget = value("budget");
    const wide = $("wide").checked;
    const res = solve(c, p, budget, wide);
    const {adaptive, fixed, bestFixed, all, choice, low, high, request} = res;
    const basis = request.bounds.map(([lo, hi], i) => names[i] + " " + lo + "–" + hi + "%");
    $("limits").textContent = "Conditional ranges · " + basis.join(" · ");
    $("policy").textContent = choice;
    $("bars").replaceChildren();
    const bestOrder = [bestFixed.first, bestFixed.plus.i, bestFixed.plus.last].map(i => names[i]);
    bar("Read all three", all, all, false);
    bar("Fallback · A → B → C", fixed.score / 10000, all, choice === "FIXED");
    bar("Best fixed · " + bestOrder.join(" → "), bestFixed.score / 10000, all, false);
    bar("Adaptive candidate", adaptive.score / 10000, all, choice === "ADAPTIVE");
    $("request").textContent = JSON.stringify(request, null, 2)
      .replace(/\[\s+([0-9,\s]+)\]/g, (_, digits) => "[" + digits.trim().replace(/,\s+/g, ", ") + "]");
    if (choice === "HOLD") {
      $("advice").textContent = "Pause before spending.";
      $("reason").textContent = "A split vote can require all three checks. The worst case costs " +
        all + " credits, above the budget of " + budget + ". The bars show costs if fully funded.";
      $("band").textContent = "Minimum budget for this rule · " + all;
    } else {
      $("band").textContent = "Expected saving vs. fallback · " + sign(low) + " to " + sign(high) + " credits";
      if (choice === "ADAPTIVE") {
        $("advice").textContent = "Start with " + names[adaptive.first] + ".";
        $("reason").textContent = "After a pass, ask " + names[adaptive.plus.i] +
          ". After a failure, ask " + names[adaptive.minus.i] +
          ". The candidate saves credits on average throughout the stated range.";
      } else {
        $("advice").textContent = "Keep the fixed order.";
        $("reason").textContent = "The candidate cannot guarantee positive expected savings across the stated ranges. Start with A, then ask B. Use C only for a split.";
      }
    }
    const defaults = prices.every((v, i) => c[i] === v && p[i] === rates[i]);
    const selected = !defaults ? "" : budget === 6 ? (wide ? "uncertain" : "standard")
      : budget === 5 && !wide ? "limited" : "";
    document.querySelectorAll("[data-preset]").forEach(el => {
      el.setAttribute("aria-pressed", String(el.dataset.preset === selected));
    });
  }

  function preset(which) {
    for (let i = 0; i < 3; i++) {
      $("price" + i).value = prices[i];
      $("rate" + i).value = rates[i];
    }
    $("wide").checked = which === "uncertain";
    $("budget").value = which === "limited" ? 5 : 6;
    showLab();
  }
  document.querySelectorAll("[data-preset]").forEach(el => {
    el.onclick = () => preset(el.dataset.preset);
  });
  document.querySelector(".inputs").addEventListener("input", showLab);
  $("reset").onclick = () => preset("standard");
  showLab();

  for (const btn of document.querySelectorAll(".copy")) {
    const label = btn.textContent;
    btn.addEventListener("click", async () => {
      const target = $(btn.dataset.copy);
      try {
        await navigator.clipboard.writeText(target.textContent);
        btn.textContent = "Copied";
      } catch {
        const range = document.createRange();
        range.selectNodeContents(target);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        btn.textContent = "Selected";
      }
      setTimeout(() => { btn.textContent = label; }, 1800);
    });
  }
})();
