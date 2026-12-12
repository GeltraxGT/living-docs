"use strict";
/*
 * Living Docs demo — an honestly labelled in-browser simulation.
 *
 * This script mirrors the semantics of the real checker (see CONTRACT.md):
 * examples declare expected output with `# =>` lines, a check compares
 * actual output, drift gets a diff plus a correction proposal, and the
 * proposal's confidence follows the same rules:
 *   deterministic drift  -> confidence >= 0.90, safe to apply
 *   nondeterministic     -> confidence <= 0.40, not applicable
 *   error                -> confidence <= 0.50, proposal withheld
 * No Python runs in the browser; the tiny library below is scripted.
 */

var TIPS = [
  "Tip: water the plants",
  "Tip: back up your files",
  "Tip: stretch for a minute",
  "Tip: label your cables"
];

/* The scripted library, in two versions. v2 is the "code changed" world:
 * greet() wording changed, shipping_fee() went up, format_date() was
 * renamed (so the old name crashes), and tip_of_day() became random.
 * add() is the unchanged control. */
function library(version, runCount) {
  if (version === 1) {
    return {
      greet: function () { return "Hello, Ada!"; },
      shippingFee: function () { return "shipping: $5.00"; },
      formatDate: function () { return "2026-12-12"; },
      tipOfDay: function () { return "Tip: save early, save often"; },
      add: function () { return "5"; }
    };
  }
  return {
    greet: function () { return "Hi, Ada!"; },
    shippingFee: function () { return "shipping: $6.50"; },
    formatDate: null, /* renamed to format_iso_date in v2 */
    tipOfDay: function () { return TIPS[runCount % TIPS.length]; },
    add: function () { return "5"; }
  };
}

var EXAMPLES = [
  {
    id: "greet-basic",
    title: "Greeting a user",
    prose: "greet() returns a friendly greeting for the given name.",
    code: ["print(greet(\"Ada\"))"],
    expected: ["Hello, Ada!"],
    run: function (lib) { return [lib.greet()]; }
  },
  {
    id: "shipping-fee",
    title: "Shipping fee",
    prose: "A 2 kg parcel ships at the standard rate.",
    code: ["print(shipping_fee(weight_kg=2))"],
    expected: ["shipping: $5.00"],
    run: function (lib) { return [lib.shippingFee()]; }
  },
  {
    id: "add-basic",
    title: "Adding numbers (unchanged control)",
    prose: "add() has not changed between versions; this example should " +
      "keep passing and proves the checker does not raise false alarms.",
    code: ["print(add(2, 3))"],
    expected: ["5"],
    run: function (lib) { return [lib.add()]; }
  },
  {
    id: "format-date",
    title: "Formatting a date",
    prose: "format_date() renders a date in ISO form. In v2 this function " +
      "was renamed, so the documented call now crashes.",
    code: ["print(format_date(2026, 12, 12))"],
    expected: ["2026-12-12"],
    run: function (lib) {
      if (!lib.formatDate) {
        throw new Error("AttributeError: module 'acme' has no attribute " +
          "'format_date' (renamed to 'format_iso_date' in v2)");
      }
      return [lib.formatDate()];
    }
  },
  {
    id: "tip-of-day",
    title: "Tip of the day",
    prose: "tip_of_day() used to return a fixed tip. In v2 it picks one at " +
      "random, so no single expected output can be written into the doc.",
    code: ["print(tip_of_day())"],
    expected: ["Tip: save early, save often"],
    run: function (lib) { return [lib.tipOfDay()]; }
  }
];

var state = {
  version: 1,
  runCount: 0,
  results: {} /* id -> result object from the last check */
};

function el(tag, className, text) {
  var node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function sameLines(a, b) {
  return a.length === b.length && a.every(function (line, i) {
    return line === b[i];
  });
}

/* One check of one example, mirroring run_example + propose_correction. */
function checkExample(example) {
  state.runCount += 1;
  var lib = library(state.version, state.runCount);
  var actual;
  try {
    actual = example.run(lib);
  } catch (err) {
    return {
      status: "error",
      actual: [],
      error: err.message,
      proposal: {
        kind: "error",
        confidence: 0.30,
        withheld: true,
        rationale: "The example crashes (" + err.message.split(":")[0] +
          "), so no corrected expected output exists. The proposal is " +
          "withheld: documentation must not silently rewrite itself " +
          "around a crash. A human must decide whether the rename is " +
          "intended and update the documented call, or restore the old name."
      }
    };
  }
  if (sameLines(actual, example.expected)) {
    return { status: "pass", actual: actual, proposal: null };
  }
  /* Drift: re-run once to test determinism, exactly like the real tool. */
  state.runCount += 1;
  var second = example.run(library(state.version, state.runCount));
  if (sameLines(second, actual)) {
    return {
      status: "drift",
      actual: actual,
      proposal: {
        kind: "output-drift",
        confidence: 0.95,
        withheld: false,
        newExpected: actual.slice(),
        rationale: "Re-running the example produced identical output, so " +
          "the new behaviour is deterministic. Updating the documented " +
          "expected output to match is safe to propose."
      }
    };
  }
  return {
    status: "nondeterministic",
    actual: actual,
    secondActual: second,
    proposal: {
      kind: "output-drift",
      confidence: 0.35,
      withheld: true,
      rationale: "Two runs produced different output (\"" + actual[0] +
        "\" then \"" + second[0] + "\"), so this example is " +
        "nondeterministic. Confidence is low and the proposal cannot be " +
        "applied: any single expected line written into the doc would " +
        "fail on the next run. Seed the randomness or assert on the " +
        "shape of the output instead."
    }
  };
}

var STATUS_WORDS = {
  unchecked: "Not checked",
  pass: "Pass — output matches the document",
  drift: "Drift — output no longer matches the document",
  error: "Error — example crashed",
  nondeterministic: "Nondeterministic — output changes between runs"
};

function renderExample(example) {
  var result = state.results[example.id];
  var status = result ? result.status : "unchecked";

  var card = el("section", "example status-" + status);
  card.id = "example-" + example.id;
  card.setAttribute("aria-labelledby", "title-" + example.id);

  var heading = el("h3", null, example.title);
  heading.id = "title-" + example.id;
  card.appendChild(heading);
  card.appendChild(el("p", "prose", example.prose));

  var codeLines = ["```python example=" + example.id]
    .concat(example.code)
    .concat(example.expected.map(function (line) { return "# => " + line; }))
    .concat(["```"]);
  var pre = el("pre", "code");
  var code = el("code", null, codeLines.join("\n"));
  pre.appendChild(code);
  card.appendChild(pre);

  var badge = el("p", "status-badge", "Status: " + STATUS_WORDS[status]);
  card.appendChild(badge);

  if (result && result.status !== "pass") {
    if (result.error) {
      card.appendChild(el("p", "error-text", "Error: " + result.error));
    } else {
      var diff = el("pre", "diff");
      diff.setAttribute("aria-label",
        "Diff of expected versus actual output for " + example.id);
      var diffLines = ["--- expected (document)", "+++ actual (library v" +
        state.version + ")"]
        .concat(example.expected.map(function (l) { return "- " + l; }))
        .concat(result.actual.map(function (l) { return "+ " + l; }));
      if (result.secondActual) {
        diffLines.push("+ " + result.secondActual[0] + "   (second run)");
      }
      diff.textContent = diffLines.join("\n");
      card.appendChild(diff);
    }
  }

  if (result && result.proposal) {
    var proposal = result.proposal;
    var panel = el("div", "proposal");
    var pct = Math.round(proposal.confidence * 100);
    panel.appendChild(el("h4", null,
      proposal.withheld
        ? "Correction proposal withheld — confidence " +
          proposal.confidence.toFixed(2) + " (" + pct + "%, low)"
        : "Correction proposal — confidence " +
          proposal.confidence.toFixed(2) + " (" + pct + "%, high)"));
    panel.appendChild(el("p", "rationale", proposal.rationale));
    if (!proposal.withheld) {
      panel.appendChild(el("p", "proposal-change",
        "Proposed change: replace the expected line with \"# => " +
        proposal.newExpected.join("\", \"# => ") + "\"."));
      var button = el("button", "apply-proposal",
        "Apply proposal to " + example.id);
      button.type = "button";
      button.setAttribute("data-apply", example.id);
      button.addEventListener("click", function () {
        applyProposal(example.id);
      });
      panel.appendChild(button);
    } else {
      panel.appendChild(el("p", "withheld-note",
        "No apply button: this needs a human decision, not an automatic edit."));
    }
    card.appendChild(panel);
  }
  return card;
}

function render() {
  var container = document.getElementById("examples");
  container.textContent = "";
  EXAMPLES.forEach(function (example) {
    container.appendChild(renderExample(example));
  });
}

function summarise() {
  var counts = { pass: 0, drift: 0, error: 0, nondeterministic: 0 };
  EXAMPLES.forEach(function (example) {
    var result = state.results[example.id];
    if (result) counts[result.status] += 1;
  });
  var total = EXAMPLES.length;
  var summary = document.getElementById("results-summary");
  if (counts.pass === total) {
    summary.textContent = "Check complete against library v" + state.version +
      ": all " + total + " examples pass. The documentation matches the code.";
    return;
  }
  var parts = [];
  if (counts.pass) parts.push(counts.pass + " passing");
  if (counts.drift) parts.push(counts.drift + " drifted");
  if (counts.error) parts.push(counts.error + " in error");
  if (counts.nondeterministic) {
    parts.push(counts.nondeterministic + " nondeterministic");
  }
  summary.textContent = "Check complete against library v" + state.version +
    ": " + parts.join(", ") + " of " + total + " examples. " +
    "Review the flagged examples below.";
}

function runCheck() {
  state.results = {};
  EXAMPLES.forEach(function (example) {
    state.results[example.id] = checkExample(example);
  });
  render();
  summarise();
}

function applyProposal(id) {
  var example = EXAMPLES.filter(function (e) { return e.id === id; })[0];
  var result = state.results[id];
  if (!example || !result || !result.proposal || result.proposal.withheld) {
    return;
  }
  /* Rewrite the document's expected lines, then re-check just this example
   * so its green state is proven, not assumed. */
  example.expected = result.proposal.newExpected.slice();
  state.results[id] = checkExample(example);
  render();
  summarise();
  var summary = document.getElementById("results-summary");
  summary.textContent = "Proposal applied to " + id +
    ": the document now expects the new output and the re-check passes. " +
    summary.textContent;
  var card = document.getElementById("example-" + id);
  if (card) {
    card.setAttribute("tabindex", "-1");
    card.focus();
  }
}

function setVersion(version) {
  state.version = version;
  state.results = {};
  var toggle = document.getElementById("version-toggle");
  toggle.setAttribute("aria-pressed", version === 2 ? "true" : "false");
  toggle.textContent = version === 2
    ? "Code changed: library v2 (docs may be stale)"
    : "Code changed: library v1 (docs match)";
  document.getElementById("results-summary").textContent =
    "Library is now v" + version + ". Run the check to test every example " +
    "against it.";
  render();
}

function resetDemo() {
  var originals = {
    "greet-basic": ["Hello, Ada!"],
    "shipping-fee": ["shipping: $5.00"],
    "add-basic": ["5"],
    "format-date": ["2026-12-12"],
    "tip-of-day": ["Tip: save early, save often"]
  };
  EXAMPLES.forEach(function (example) {
    example.expected = originals[example.id].slice();
  });
  setVersion(1);
}

document.addEventListener("DOMContentLoaded", function () {
  document.getElementById("run-check")
    .addEventListener("click", runCheck);
  document.getElementById("reset-demo")
    .addEventListener("click", resetDemo);
  document.getElementById("version-toggle")
    .addEventListener("click", function () {
      setVersion(state.version === 1 ? 2 : 1);
    });

  render();

  /* Brief loading state first; shorter when reduced motion is preferred. */
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.setTimeout(function () {
    document.getElementById("loading").hidden = true;
    document.getElementById("docs-page").hidden = false;
  }, reduced ? 50 : 600);
});
