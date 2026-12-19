(() => {
  const STYLE = `
    :host { all: initial; }
    section { position: fixed; left: 16px; bottom: 16px; z-index: 2147483647; box-sizing: border-box; width: min(320px, calc(100vw - 32px));
      max-height: 60vh; overflow: auto; padding: 14px; border: 1px solid #c9ced6; border-radius: 8px; background: #fff; color: #1b1f24;
      font: 14px/1.45 "Segoe UI", system-ui, sans-serif; box-shadow: 0 4px 16px rgb(0 0 0 / 18%); }
    h2 { margin: 0 0 4px; font-size: 15px; }
    p { margin: 0 0 10px; }
    p:empty, ul:empty { display: none; }
    ul { margin: 0 0 10px; padding-left: 18px; }
    button { width: 100%; padding: 9px 12px; border: 0; border-radius: 6px; background: #1f5fbf; color: #fff; font: inherit; cursor: pointer; }
    button:disabled { opacity: .6; cursor: default; }
    button:focus-visible { outline: 2px solid #1b1f24; outline-offset: 2px; }
    small { display: block; margin-top: 8px; color: #59636e; }
    @media (prefers-color-scheme: dark) {
      section { background: #1d2127; color: #e8eaed; border-color: #3b424c; }
      small { color: #a9b1bb; }
      button:focus-visible { outline-color: #e8eaed; }
    }`;

  let host;
  let parts;
  let data;
  let step = "";
  let busy = false;

  async function ask(message) {
    const { result, error } = await chrome.runtime.sendMessage(message);
    if (error) throw new Error(error);
    return result;
  }

  function show(text, items = []) {
    parts.text.textContent = text;
    parts.list.replaceChildren(...items.map((item) => Object.assign(document.createElement("li"), { textContent: item })));
  }

  async function attachResume() {
    if (!data.application || !OfferForm.needsResume()) return "";
    show("Прикрепляю резюме…");
    const content = Uint8Array.from(atob(await ask({ type: "resume", id: data.application.id })), (char) => char.charCodeAt(0));
    const attached = await OfferForm.attach(new File([content], data.application.file, { type: "application/pdf" }));
    return attached ? "Резюме прикреплено. " : "Резюме не прикрепилось, добавьте его сами. ";
  }

  async function run() {
    if (busy) return;
    busy = true;
    parts.button.disabled = true;
    try {
      data = await ask({ type: "data", url: location.href });
      const resume = await attachResume();
      show("Заполняю…");
      const count = await OfferForm.fill(data);
      const left = OfferForm.missing();
      show(`${resume}Заполнено полей: ${count}. ${left.length ? "Осталось обязательное:" : "Проверьте ответы и переходите дальше."}`, left);
    } catch (error) {
      show(error.message);
    } finally {
      step = OfferForm.step();
      busy = false;
      parts.button.disabled = false;
    }
  }

  function open() {
    host = document.createElement("div");
    const root = host.attachShadow({ mode: "closed" });
    const make = (tag, text = "") => Object.assign(document.createElement(tag), { textContent: text });
    parts = { text: make("p", "Заполню известные поля этого шага и следующих."), list: make("ul"), button: make("button", "Заполнить") };
    parts.text.setAttribute("role", "status");
    parts.button.type = "button";
    parts.button.addEventListener("click", (event) => { if (event.isTrusted) run(); });
    const section = make("section");
    section.append(make("h2", "Offer Checker"), parts.text, parts.list, parts.button, make("small", "Кнопки сайта нажимаете вы. Заполненное вами не меняется."));
    root.append(make("style", STYLE), section);
    document.body.append(host);
  }

  function check() {
    const isForm = /^\/vacancies\/[^/]+\/[^/]+\/apply\/?$/.test(location.pathname);
    if (!isForm) {
      host?.remove();
      host = null;
      data = null;
      step = "";
      return;
    }
    if (!host) open();
    const current = OfferForm.step();
    if (data && !busy && current && current !== step) run();
  }

  check();
  setInterval(check, 1000);
})();
