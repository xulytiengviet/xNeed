"use strict";

(() => {
  const $ = id => document.getElementById("flow-" + id);
  const checks = {
    fresh_cache: ["Cache", "Is the cached reading fresh?", "A reading from the last five minutes qualifies. A fresh hit skips the paid lookup."],
    paid_lookup: ["Paid lookup", "Did the provider return a usable reading?", "The cache missed. The host would check the quote before authorizing this read."],
    local_index: ["Local index", "Does a local source contain all the terms?", "A match in the local index settles the search for free."],
    specialist_search: ["Specialist search", "Did the specialist catalog find a match?", "The catalog costs more per query than web search. Its higher modeled hit rate makes it cheaper to try first on average."],
    web_search: ["Web search", "Did the web search find a match?", "Both earlier sources missed. This is the last available source."],
    exact_passage: ["Exact passage", "Is there an exact passage match?", "The retrieval agent needs a qualifying passage with a source reference."],
    lexical_passages: ["Lexical retrieval", "Does a passage cover enough query terms?", "The example requires at least 65% term coverage. A hit skips vector retrieval."],
    vector_passages: ["Vector retrieval", "Did a passage reach the similarity threshold?", "The offline example compares fixture vectors and requires cosine similarity of at least 0.90."],
    valid_schema: ["Schema", "Are the required fields present and numeric?", "A valid record needs an integer ID and two finite coordinates. Any failed check rejects it."],
    unique_record: ["Unique ID", "Is this record ID new?", "An existing ID ends validation before the coordinate check."],
    valid_domain: ["Coordinate range", "Are the coordinates in range?", "Latitude must be between −90 and 90 degrees. Longitude must be between −180 and 180 degrees."]
  };
  const results = {
    "paid-api": ["No qualifying reading", "Use the station reading"],
    search: ["No matching source", "Use the matching source"],
    rag: ["Insufficient evidence", "Return the passage and citation"],
    data: ["Reject the record", "Accept the record"]
  };
  let name = "paid-api";
  let path = "";

  function render() {
    const sample = window.xneedCases[name];
    const request = {...sample.request};
    const tight = $("tight").checked;
    if (tight) request.budget -= 1;
    const packet = tight ? sample.hold : sample.steps[path];
    const data = name === "data";
    const ask = packet.status === "ASK";
    const history = Array.from(path, (bit, i) => ({
      tool: sample.steps[path.slice(0, i)].tool,
      value: bit === "1" ? 1 : -1,
      evidence_ref: "read-" + i
    }));
    $("state").textContent = packet.status;
    $("state").dataset.status = packet.status;
    $("spent").textContent = packet.spent + " / " + request.budget + " credits used";
    $("request").textContent = JSON.stringify({request, history}, null, 2);
    $("response").textContent = JSON.stringify(packet, null, 2);
    $("no").hidden = $("yes").hidden = !ask;
    $("no").textContent = data ? "Fail" : "Miss";
    $("yes").textContent = data ? "Pass" : "Hit";
    if (ask) {
      $("question").textContent = checks[packet.tool][1];
      $("reason").textContent = checks[packet.tool][2];
    } else if (tight) {
      $("question").textContent = "Pause before the first read";
      $("reason").textContent = "One possible path costs " + sample.steps[""].worst +
        " credits. The agent cannot guarantee a decision with only " + request.budget + ".";
    } else {
      $("question").textContent = results[name][packet.decision === 1 ? 1 : 0];
      $("reason").textContent = "The evidence settles the rule after " + path.length +
        (path.length === 1 ? " read. " : " reads. ") + packet.remaining +
        (packet.remaining === 1 ? " credit remains." : " credits remain.");
    }
    // Follow the longest path in these OR/AND profiles to show the chosen order.
    const route = data ? "1" : "0";
    const list = $("list");
    list.replaceChildren();
    for (let i = 0; i < request.tools.length; i++) {
      const {tool, price} = sample.steps[route.repeat(i)];
      const row = document.createElement("li");
      const previous = history[i];
      const now = ask && tool === packet.tool;
      const status = previous ? (previous.value === 1 ? $("yes").textContent : $("no").textContent)
        : tight ? "On hold" : !ask ? "Skipped" : now ? "Next" : "Waiting";
      row.className = previous ? "read" : now ? "current" : "";
      for (const label of [checks[tool][0], price === 0 ? "Free" : price + (price === 1 ? " credit" : " credits"), status]) {
        const cell = document.createElement("span");
        cell.textContent = label;
        row.appendChild(cell);
      }
      list.appendChild(row);
    }
  }
  function reset() {
    path = "";
    $("tight").checked = false;
    render();
  }
  const tabs = document.querySelectorAll("[data-flow]");
  for (const button of tabs) {
    button.onclick = () => {
      name = button.dataset.flow;
      for (const other of tabs) other.setAttribute("aria-pressed", String(button === other));
      reset();
    };
  }
  function answer(bit) {
    path += bit;
    render();
    if ($("yes").hidden) $("restart").focus({preventScroll: true});
  }
  $("yes").onclick = () => answer("1");
  $("no").onclick = () => answer("0");
  $("restart").onclick = reset;
  $("tight").onchange = () => { path = ""; render(); };
  reset();
})();
