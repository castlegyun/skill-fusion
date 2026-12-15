"use strict";

const example = document.querySelector("#example");
if (example) {
  const goal = document.querySelector("#goal");
  example.hidden = false;
  example.onclick = () => {
    goal.value = goal.placeholder.replace(/^예: /, "");
    goal.dispatchEvent(new Event("input", {bubbles: true}));
    goal.focus();
  };
}

document.querySelectorAll("[data-goal]").forEach((chip) => {
  chip.addEventListener("click", () => {
    const goal = chip.closest("form")?.querySelector("textarea[name=goal]") || document.querySelector("#goal");
    if (!goal) return;
    goal.value = chip.dataset.goal;
    goal.dispatchEvent(new Event("input", {bubbles: true}));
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
    const note = document.getElementById("progress");
    note.textContent = "진행 상황을 불러오지 못했습니다. 같은 호출이 두 번 나가지 않게 멈췄어요. 저장된 상태를 먼저 확인하세요.";
    note.hidden = false;
    document.getElementById("refresh").hidden = false;
  });
}

// 첫 화면(.home): 글자 수, 고른 예시 표시, 접힌 설정의 요약, 빈 칸 오류 때 접힌 칸 열기.
const home = document.querySelector(".home form");
if (home) {
  const goal = home.querySelector("#goal");
  const count = home.querySelector("#count");
  const chips = [...home.querySelectorAll("[data-goal]")];
  const urls = home.querySelector("#candidate_urls");
  const skillState = home.querySelector("#skill-state");
  const modelState = home.querySelector("#model-state");
  const sync = () => {
    if (count) count.textContent = goal.value.length.toLocaleString("ko-KR") + " / 1,000자";
    chips.forEach(c => c.setAttribute("aria-pressed", String(goal.value === c.dataset.goal)));
    // required는 공백만 넣어도 통과하므로 직접 막는다(서버는 422로 돌려보냄)
    goal.setCustomValidity(goal.value && !goal.value.trim() ? "원하는 작업을 한 문장으로 적거나 위의 예시를 하나 선택해 주세요." : "");
    if (urls && skillState) {
      const n = urls.value.split(/\r?\n/).filter(l => l.trim()).length;
      skillState.textContent = n ? `주소 ${n}개 입력` : "자동으로 찾기";
      urls.setCustomValidity(n > 3 ? "스킬 주소는 최대 3개까지 입력할 수 있어요." : "");
    }
    if (modelState) {
      const f = home.elements;
      const changed = f.description.value !== "detailed" || f.fixed_control.checked || !f.improve.checked
        || f.max_tasks.value !== "38" || f.max_calls.value !== "100";
      modelState.textContent = (f.provider.value === "claude_cli" ? "Claude" : "Codex") + (changed ? " 설정 변경됨" : " 기본 설정");
    }
  };
  home.addEventListener("input", sync);
  home.addEventListener("change", sync);
  home.addEventListener("invalid", (event) => {
    for (let p = event.target.parentElement; p && p !== home; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
    if (event.target === goal && !goal.value.trim()) goal.setCustomValidity("원하는 작업을 한 문장으로 적거나 위의 예시를 하나 선택해 주세요.");
  }, true);
  window.addEventListener("pageshow", sync);
  sync();
}
