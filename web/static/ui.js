"use strict";

const example = document.querySelector("#example");
if (example) {
  const goal = document.querySelector("#goal");
  example.hidden = false;
  example.onclick = () => {
    goal.value = goal.placeholder;
    goal.focus();
  };
}

document.querySelectorAll("[data-goal]").forEach((chip) => {
  chip.addEventListener("click", () => {
    const goal = chip.closest("form")?.querySelector("textarea[name=goal]") || document.querySelector("#goal");
    if (!goal) return;
    goal.value = chip.dataset.goal;
    goal.focus();
  });
});

let stopped = false;
document.addEventListener("submit", (event) => {
  if (event.submitter?.id === "cancel" && !confirm("이 실험을 취소할까요?")) {
    event.preventDefault();
    return;
  }
  stopped = true;
  if (event.submitter) event.submitter.disabled = true;
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) location.reload();
});

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

async function refresh() {
  const response = await fetch(location.pathname, {cache: "no-store"});
  if (!response.ok) throw new Error();
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  if (stopped) return;
  const current = document.querySelector("main");
  const next = page.querySelector("main");
  if (!next || next.dataset.id !== current.dataset.id) throw new Error();
  if (!next.querySelector("#poll")) {
    stopped = true;
    location.reload();
  } else if (next.dataset.version !== current.dataset.version ||
             next.dataset.state !== current.dataset.state) {
    const focused = document.activeElement.id;
    current.replaceWith(next);
    if (focused) document.getElementById(focused)?.focus({preventScroll: true});
  }
}

// Only one step can be outstanding. Keep displaying pending traces during long model calls.
async function run() {
  while (!stopped) {
    const form = document.getElementById("poll");
    let pending = true;
    const step = fetch(form.action, {
      method: "POST",
      body: new URLSearchParams(new FormData(form)),
      redirect: "error"
    }).then(response => {
      // The server returns 204 for an already active step. A 409 requires
      // review; do not resubmit the same failed version forever.
      if (response.status !== 204) throw new Error();
    }).finally(() => { pending = false; });
    do {
      await Promise.race([step, wait(1500)]);
      if (stopped) return;
      await refresh();
    } while (pending && !stopped);
    await step;
    await wait(450);
  }
}

if (document.getElementById("poll")) {
  run().catch(() => {
    if (stopped) return;
    document.getElementById("progress").textContent =
      "서버 응답을 확인하지 못했습니다. 중복 호출을 피하려면 저장된 상태를 먼저 확인하세요.";
    document.getElementById("refresh").hidden = false;
  });
}
