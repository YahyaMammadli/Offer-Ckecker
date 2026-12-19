const LISTS = {
  ready: { name: "К отправке", empty: "Готовых откликов нет. Программа сама готовит резюме и письмо, когда в вакансии есть C# или .NET и требования достаточно совпадают с CV. Посмотрите раздел «Почти подходят»: там вакансии, для которых отклик можно подготовить одной кнопкой." },
  near: { name: "Почти подходят", empty: "Сейчас таких вакансий нет." },
  sent: { name: "Отправлено", empty: "Вы ещё не отправили ни одного отклика." },
  replies: { name: "Ответы", empty: "Ответов пока нет. Программа проверяет почту каждые 15 минут и показывает здесь письма работодателей." },
  skipped: { name: "Пропущено", empty: "Здесь появятся отклики, которые вы пропустили." },
  rejected: { name: "Отсеяно", empty: "Отсеянных вакансий нет." },
};
const PAGES = { ...LISTS, stats: { name: "Статистика" }, settings: { name: "Настройки" } };
const STATUS = { ready: "Готов к отправке", sending: "Отправляется", sent: "Отправлен", failed: "Ошибка отправки", skipped: "Пропущен" };
const OUTCOMES = { "": "Нет ответа", replied: "Ответили", interview: "Интервью", offer: "Оффер", rejected: "Отказ" };
const REPLIES = { rejected: "Отказ", interview: "Приглашение на интервью", offer: "Оффер", replied: "Ответ", auto: "Автоответ: отклик получен", bounce: "Письмо не доставлено" };
const MATCHED = { thread: "ответ на ваше письмо", address: "отправитель из той же компании", company: "найдено по названию компании, проверьте" };
const LEVELS = { intern: "Стажировка", junior: "Junior", open: "Не указан", senior: "Выше Junior" };
const LANGUAGES = { az: "азербайджанский", en: "английский" };
const RUN_STATUS = { running: "Идёт", done: "Готово", failed: "Ошибка", interrupted: "Прервано" };

const main = document.getElementById("main");
const state = { page: "ready", source: "", search: "", selected: null, summary: null, request: 0, dirty: false };

function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

async function api(path, method = "GET", body) {
  const options = { method, headers: { "X-Offer-Checker": "1" } };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error("Программа не отвечает. Проверьте, что она запущена.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Проверьте введённые значения");
  return data;
}

let toastTimer;
function toast(text) {
  const node = document.getElementById("toast");
  node.textContent = text;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.hidden = true; }, 6000);
}

async function act(button, work) {
  button.disabled = true;
  try {
    await work();
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
}

function date(value, withTime = false) {
  if (!value) return "не указана";
  const options = { day: "2-digit", month: "2-digit", year: "numeric" };
  if (withTime) Object.assign(options, { hour: "2-digit", minute: "2-digit" });
  return new Date(value).toLocaleString("ru-RU", options);
}

function webLink(url, text) {
  return /^https?:\/\//i.test(url || "") ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text) : null;
}

function confirmLeave() {
  if (!state.dirty) return true;
  if (!window.confirm("Изменения не сохранены. Уйти без сохранения?")) return false;
  state.dirty = false;
  return true;
}

async function loadSummary() {
  const summary = await api("summary");
  const previous = state.summary;
  const finished = previous?.running && !summary.running;
  state.summary = summary;
  const run = summary.last_run;
  document.getElementById("run-info").textContent = summary.running
    ? "Идёт проверка сайтов, обычно 1–2 минуты"
    : run ? `Последняя проверка: ${date(run.StartedAt, true)}${run.Status === "done" ? "" : `, ${(RUN_STATUS[run.Status] || run.Status).toLowerCase()}`}` : "Проверок ещё не было";
  document.getElementById("run").disabled = summary.running;
  const notice = document.getElementById("notice");
  notice.hidden = summary.mail_ready && !summary.inbox_error;
  notice.textContent = summary.inbox_error || "Почта не подключена, письма не отправляются и ответы не читаются. Впишите SMTP_USER и SMTP_PASSWORD в файл .env и перезапустите программу.";
  document.title = summary.unread ? `(${summary.unread}) Offer Checker` : "Offer Checker";
  renderTabs();
  const newReplies = previous && summary.unread > previous.unread;
  if (newReplies) toast(`Новые ответы работодателей: ${summary.unread}`);
  if ((finished || (newReplies && state.page === "replies")) && !state.dirty) await renderPage();
}

function renderTabs() {
  const tabs = document.getElementById("tabs");
  tabs.replaceChildren(...Object.entries(PAGES).map(([code, page]) => el("button", {
    type: "button",
    "aria-current": state.page === code ? "page" : undefined,
    onclick: () => openPage(code),
  }, code in LISTS && state.summary ? `${page.name} (${state.summary.counts[code]}${code === "replies" && state.summary.unread ? `, новых: ${state.summary.unread}` : ""})` : page.name)));
}

async function openPage(page, selected = null) {
  if (!confirmLeave()) return;
  Object.assign(state, { page, selected });
  location.hash = page;
  renderTabs();
  await renderPage();
}

async function renderPage() {
  const request = ++state.request;
  state.dirty = false;
  try {
    const content = state.page === "stats" ? await statsPage() : state.page === "settings" ? await settingsPage() : await listPage();
    if (request === state.request) main.replaceChildren(...content);
  } catch (error) {
    if (request === state.request) main.replaceChildren(el("p", { class: "panel bad" }, error.message));
  }
}

async function refresh() {
  await loadSummary();
  await renderPage();
}

async function listPage() {
  const split = el("div", { class: "split" });
  const list = el("div", { class: "list" });
  const total = el("p", { class: "muted" });
  const more = el("button", { type: "button" }, "Показать ещё");
  const area = el("div", { class: "detail-area" });
  let offset = 0;
  let loading = 0;

  async function load(reset) {
    const current = ++loading;
    if (reset) offset = 0;
    const query = new URLSearchParams({ view: state.page, source: state.source, search: state.search, offset });
    const data = await api(`vacancies?${query}`);
    if (current !== loading) return null;
    if (reset) list.replaceChildren();
    list.append(...data.items.map((item) => row(item, show)));
    offset += data.items.length;
    total.textContent = data.total ? `Найдено: ${data.total}` : "";
    more.hidden = offset >= data.total;
    split.classList.toggle("blank", !data.total);
    if (!data.total) area.replaceChildren();
    if (!data.total) {
      const filtered = state.source || state.search;
      list.append(el("p", { class: "empty" }, filtered ? "По этому фильтру ничего не найдено." : LISTS[state.page].empty));
    }
    return data;
  }

  async function show(id, open = true) {
    if (!confirmLeave()) return;
    state.selected = id;
    for (const node of list.querySelectorAll(".item")) node.setAttribute("aria-current", String(node.dataset.id === String(id)));
    const data = await api(`vacancies/${id}`);
    if (state.selected !== id) return;
    area.replaceChildren(detail(data, () => split.classList.remove("open")));
    split.classList.toggle("open", open);
    if (data.replies.some((reply) => !reply.IsRead) && (open || state.page === "replies")) {
      await api(`applications/${data.application.Id}/read`, "POST");
      await loadSummary();
    }
    if (open && matchMedia("(max-width: 860px)").matches) window.scrollTo(0, 0);
  }

  const source = el("select", { "aria-label": "Сайт", onchange: (event) => change("source", event.target.value) },
    el("option", { value: "" }, "Все сайты"),
    state.summary.sources.map((item) => el("option", { value: item.Code }, item.Name)));
  source.value = state.source;
  let timer;
  const search = el("input", {
    type: "search", placeholder: "Должность или компания", "aria-label": "Поиск по должности или компании", value: state.search,
    oninput: (event) => {
      clearTimeout(timer);
      timer = setTimeout(() => change("search", event.target.value), 300);
    },
  });

  function change(key, value) {
    state[key] = value;
    load(true).catch((error) => toast(error.message));
  }

  more.addEventListener("click", () => act(more, () => load(false)));
  const data = await load(true);
  split.append(el("div", { class: "side" }, list, total, more), area);
  const first = state.selected ?? data?.items[0]?.Id;
  if (first) await show(first, state.selected !== null);
  const mail = state.page === "replies" && state.summary.mail_ready && el("button", {
    type: "button",
    onclick: (event) => act(event.currentTarget, async () => {
      const { added } = await api("inbox/check", "POST");
      toast(added ? `Новых писем: ${added}` : "Новых писем нет");
      await refresh();
    }),
  }, "Проверить почту");
  const checked = mail && state.summary.inbox_checked_at && el("span", { class: "muted" }, `Почта проверена ${date(state.summary.inbox_checked_at, true)}`);
  return [el("div", { class: "filters" }, source, search, mail || "", checked || ""), split];
}

function row(item, show) {
  const label = item.Status === "failed" ? "Ошибка отправки" : item.Status === "sent" ? `Отправлено ${date(item.SentAt)}` : null;
  const outcome = item.Status === "sent" && item.Outcome ? OUTCOMES[item.Outcome] : null;
  const reply = item.LastReply ? `${item.Unread ? "Новый ответ" : "Ответ"} ${date(item.LastReply)}` : null;
  return el("button", {
    type: "button", class: "item", "data-id": String(item.Id),
    onclick: () => show(item.Id).catch((error) => toast(error.message)),
  },
  el("strong", {}, item.Title),
  item.Chance > 0 && el("span", { class: "chance", title: "Совпадение требований с CV" }, `${item.MatchScore}%`),
  el("small", {}, [item.Chance > 0 && `Шанс ${item.Chance}%`, item.Company || "Компания не указана", item.Source, label, reply, outcome].filter(Boolean).join(" · ")));
}

function facts(entries) {
  return el("dl", { class: "facts" }, entries.filter(([, value]) => value).map(([name, value, big]) =>
    el("div", {}, el("dt", {}, name), el("dd", { class: big ? "big" : undefined }, value))));
}

function bullets(title, items) {
  return items.length ? el("section", {}, el("h3", {}, title), el("ul", {}, items.map((item) => el("li", {}, item)))) : null;
}

function detail({ vacancy, application, replies }, close) {
  const analysis = vacancy.Analysis;
  const breakdown = Object.entries(analysis.breakdown).filter(([, value]) => value).map(([name, value]) => `${name}: ${value}`);
  const duplicate = vacancy.Decision === "duplicate" && el("p", { class: "muted" }, "Такая же вакансия этой компании уже есть в списке.");
  return el("article", { class: "panel detail" },
    el("button", { type: "button", class: "back", onclick: () => { if (confirmLeave()) close(); } }, "К списку"),
    el("header", {}, el("h2", {}, vacancy.Title),
      el("p", { class: "muted" }, [vacancy.Company || "Компания не указана", vacancy.Location].filter(Boolean).join(", ")),
      el("p", {}, webLink(vacancy.Url, `Открыть вакансию на ${vacancy.Source}`))),
    duplicate,
    replies.length > 0 && repliesBlock(replies),
    facts([
      ["Оценка шанса", vacancy.Chance ? `${vacancy.Chance}%` : "", true],
      ["Совпадение требований", `${vacancy.MatchScore}%`, true],
      ["Уровень", LEVELS[analysis.level]],
      ["Опубликована", date(vacancy.PostedAt)],
      ["Действует до", vacancy.ExpiresAt ? date(vacancy.ExpiresAt) : ""],
    ]),
    el("div", { class: "columns" }, bullets("За", analysis.pros), bullets("Против", analysis.cons)),
    el("p", { class: "muted" }, `Требования (${breakdown.join(", ") || "не распознаны"}). Каждый год нужного опыта считается как одно невыполненное требование. Шанс рассчитан по правилам программы, это ориентир, а не точный прогноз.`),
    application ? applicationBlock(vacancy, application) : prepareBlock(vacancy),
    el("details", {}, el("summary", {}, "Текст вакансии"), el("p", { class: "description" }, vacancy.Description || "Текст не указан")));
}

function repliesBlock(replies) {
  return el("section", { class: "replies" }, el("h3", {}, "Ответы работодателя"), replies.map((reply) => el("article", { class: "reply" },
    el("p", {}, el("strong", { class: ["rejected", "bounce"].includes(reply.Kind) ? "bad" : ["interview", "offer"].includes(reply.Kind) ? "good" : undefined }, REPLIES[reply.Kind]),
      el("span", { class: "muted" }, ` · ${date(reply.ReceivedAt, true)}`)),
    el("p", { class: "muted" }, `${reply.FromName ? `${reply.FromName}, ` : ""}${reply.FromEmail}. ${MATCHED[reply.MatchedBy]}`),
    el("p", {}, reply.Subject || "Без темы"),
    el("p", { class: "description" }, reply.Body || "Текст письма пуст, откройте его в почте."))));
}

function prepareBlock(vacancy) {
  return el("section", {}, el("button", {
    type: "button", class: "primary",
    onclick: (event) => act(event.currentTarget, async () => {
      toast("Готовлю резюме и письмо, это займёт несколько секунд");
      await api(`vacancies/${vacancy.Id}/prepare`, "POST");
      await loadSummary();
      await openPage("ready", vacancy.Id);
      toast("Отклик готов. Проверьте письмо и резюме.");
    }),
  }, "Подготовить резюме и письмо"));
}

function applicationBlock(vacancy, application) {
  const id = application.Id;
  const editable = ["ready", "failed"].includes(application.Status);
  const email = el("input", { type: "email", value: application.ToEmail, disabled: !editable });
  const subject = el("input", { type: "text", value: application.Subject, disabled: !editable });
  const letter = el("textarea", { disabled: !editable });
  letter.value = application.LetterText;

  const changed = () => email.value !== application.ToEmail || subject.value !== application.Subject || letter.value !== application.LetterText;
  const save = async () => {
    if (!changed()) return;
    await api(`applications/${id}`, "PUT", { to_email: email.value, subject: subject.value, letter: letter.value });
    Object.assign(application, { ToEmail: email.value.trim(), Subject: subject.value.trim(), LetterText: letter.value });
    state.dirty = false;
  };

  const sendButton = el("button", {
    type: "button", class: "primary",
    onclick: (event) => act(event.currentTarget, async () => {
      await save();
      if (!window.confirm(`Отправить письмо и резюме на ${application.ToEmail}?`)) return;
      try {
        await api(`applications/${id}/send`, "POST");
        toast(`Отправлено: ${application.ToEmail}`);
        state.selected = null;
      } finally {
        await refresh();
      }
    }),
  }, "Отправить");
  const status = (value, text, style) => el("button", {
    type: "button", class: style,
    onclick: (event) => act(event.currentTarget, async () => {
      if (value !== "skipped") await save();
      state.dirty = false;
      await api(`applications/${id}/status`, "POST", { status: value });
      state.selected = null;
      await refresh();
    }),
  }, text);
  const copyButton = el("button", {
    type: "button",
    onclick: (event) => act(event.currentTarget, async () => {
      await navigator.clipboard.writeText(letter.value);
      toast("Письмо скопировано");
    }),
  }, "Скопировать письмо");
  const saveButton = el("button", {
    type: "button", disabled: true,
    onclick: async (event) => {
      await act(event.currentTarget, async () => { await save(); toast("Сохранено"); });
      update();
    },
  }, "Сохранить изменения");
  const form = formLink(vacancy);
  const hint = el("p", { class: "muted" }, !form
    ? "В вакансии нет email. Откройте сайт, прикрепите резюме и вставьте письмо, затем нажмите «Отметить отправленным»."
    : document.documentElement.dataset.extension
      ? "Отклик принимают через анкету. Откройте её и нажмите «Заполнить» в окошке слева внизу. Проверьте ответы, отправьте анкету сами и нажмите здесь «Отметить отправленным»."
      : "Отклик принимают через анкету. Чтобы она заполнялась сама, установите расширение: «Настройки», раздел «Анкеты Glorri».");
  const site = form || webLink(vacancy.ApplyUrl || vacancy.Url, "Открыть страницу отклика");

  function update() {
    state.dirty = editable && changed();
    saveButton.disabled = !state.dirty;
    sendButton.hidden = !email.value.trim();
    sendButton.disabled = !state.summary.mail_ready;
    hint.hidden = Boolean(email.value.trim());
  }
  for (const field of [email, subject, letter]) field.addEventListener("input", update);

  const outcome = el("select", {
    onchange: async (event) => {
      try {
        await api(`applications/${id}/outcome`, "POST", { outcome: event.target.value });
        toast("Результат сохранён");
      } catch (error) {
        toast(error.message);
      }
    },
  }, Object.entries(OUTCOMES).map(([value, name]) => el("option", { value }, name)));
  outcome.value = application.Outcome || "";

  const buttons = editable
    ? [sendButton, site, status("sent", "Отметить отправленным"), status("skipped", "Пропустить")]
    : application.Status === "skipped" ? [status("ready", "Вернуть в «К отправке»")] : [];
  const pdf = `/api/applications/${id}/resume.pdf`;
  const block = el("section", { class: "detail" },
    facts([
      ["Отклик", STATUS[application.Status]],
      ["Отправлен", application.SentAt ? date(application.SentAt, true) : ""],
      ["Способ", application.Status === "sent" ? (application.Method === "email" ? "Письмо" : "Форма на сайте") : ""],
    ]),
    application.Error && el("p", { class: "bad" }, application.Error),
    application.Status === "sent" && el("label", { class: "field" }, el("span", {}, "Результат. Определяется по ответу, можно исправить"), outcome),
    editable && hint,
    buttons.length > 0 && el("div", { class: "actions" }, buttons),
    el("section", {}, el("h3", {}, `Письмо, ${LANGUAGES[application.LetterLanguage]}`),
      el("label", { class: "field" }, el("span", {}, "Кому"), email),
      el("label", { class: "field" }, el("span", {}, "Тема"), subject),
      el("label", { class: "field" }, el("span", {}, "Текст"), letter),
      el("div", { class: "actions", style: "margin-top: 10px" }, editable && saveButton, copyButton)),
    el("section", {}, el("h3", {}, `Резюме, ${LANGUAGES[application.ResumeLanguage]}`),
      el("details", {}, el("summary", {}, "Что изменено под вакансию"), el("ul", {}, application.Changes.map((change) => el("li", {}, change)))),
      el("p", { class: "actions", style: "margin: 8px 0" },
        el("a", { href: pdf, target: "_blank" }, "Открыть PDF"),
        el("a", { href: `${pdf}?download=true` }, "Скачать PDF"),
        el("a", { href: `/api/applications/${id}/resume.docx` }, "Скачать DOCX")),
      el("iframe", { src: `${pdf}#toolbar=0&view=FitH`, title: "Резюме для этой вакансии" })));
  update();
  return block;
}

function table(headers, rows) {
  return el("div", { class: "table" }, el("table", {},
    el("thead", {}, el("tr", {}, headers.map(([name, numeric]) => el("th", { class: numeric ? "number" : undefined, scope: "col" }, name)))),
    el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((cell, index) =>
      el("td", { class: headers[index][1] ? "number" : undefined }, cell ?? "–")))))));
}

function formLink(vacancy) {
  const found = /^(https:\/\/jobs\.glorri\.(?:az|com)\/vacancies\/[\w-]+\/[\w-]+)(?:\/apply)?\/?(\?.*)?$/i.exec(vacancy.ApplyUrl || "");
  return found && webLink(`${found[1]}/apply${found[2] || ""}`, "Заполнить анкету");
}

async function statsPage() {
  const { sources, runs } = await api("stats");
  const max = Math.max(1, ...sources.map((source) => source.Suitable));
  const bars = sources.map((source) => el("div", {
    class: "bar", title: `${source.Name}: подходят ${source.Suitable} из ${source.Relevant} вакансий`,
  }, el("span", {}, source.Name),
  el("div", { class: "track" },
    source.Suitable > 0 && el("div", { class: "fill", style: `width: calc((100% - 40px) * ${source.Suitable / max})` }),
    el("span", { class: "value" }, String(source.Suitable)))));
  return [
    el("section", { class: "panel" }, el("h2", {}, "Где больше подходящих вакансий"),
      el("p", { class: "muted" }, "Подходящие: с готовым откликом и из «Почти подходят», за всё время"),
      el("div", { class: "bars" }, bars)),
    el("section", { class: "panel" }, el("h2", {}, "Все сайты"),
      table([["Сайт"], ["Регион"], ["Просмотрено в последний раз", true], ["По теме", true], ["Подходят", true], ["Совпадение выше порога", true], ["Отправлено", true], ["Ответы", true], ["Последняя проверка"]],
        sources.map((source) => [webLink(source.HomeUrl, source.Name), source.Region, source.LastFound, source.Relevant, source.Suitable, source.Matches, source.Sent, source.Answers,
          !source.IsEnabled ? "Выключен" : source.LastError ? el("span", { class: "bad" }, source.LastError) : source.LastRun ? el("span", { class: "good" }, "Без ошибок") : "Ещё не было"]))),
    el("section", { class: "panel" }, el("h2", {}, "История проверок"),
      runs.length ? table([["Начало"], ["Статус"], ["Просмотрено", true], ["Новых по теме", true], ["Подходят", true], ["Ошибка"]],
        runs.map((run) => [date(run.StartedAt, true), RUN_STATUS[run.Status] || run.Status, run.Found, run.NewCount, run.Matched, run.Error || ""])) : el("p", { class: "muted" }, "Проверок ещё не было")),
  ];
}

async function settingsPage() {
  const [settings, { sources }, profile] = await Promise.all([api("settings"), api("stats"), api("profile")]);
  const fields = [
    ["run_hour", "Час ежедневной проверки", "Если компьютер был выключен, проверка начнётся после запуска программы.", 0, 23],
    ["min_match", "Совпадение требований с CV, %", "Учитываются только вакансии, где есть C# или .NET. Отклик готовится сам, если совпадает не меньше. Стажировки готовятся всегда.", 50, 100],
    ["auto_send", "Отправлять письма без проверки", "Выключено: каждое письмо вы подтверждаете сами. Включено: письма уходят сразу после ежедневной проверки."],
    ["daily_limit", "Сколько писем в день отправлять без проверки", "", 0, 100],
  ];
  const inputs = {};
  const form = el("form", {
    class: "settings",
    oninput: () => { state.dirty = true; },
    onsubmit: (event) => {
      event.preventDefault();
      act(event.submitter, async () => {
        const values = Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, input.type === "checkbox" ? Number(input.checked) : Number(input.value)]));
        if (values.auto_send && !settings.auto_send && !window.confirm("Письма будут уходить работодателям без вашей проверки. Включить?")) return;
        const result = await api("settings", "PUT", values);
        Object.assign(settings, values);
        state.dirty = false;
        await loadSummary();
        toast(result.preparing ? `Настройки сохранены. Готовлю отклики: ${result.preparing}, они появятся в «К отправке»` : "Настройки сохранены");
      });
    },
  }, fields.map(([key, name, hint, min, max]) => {
    const checkbox = min === undefined;
    inputs[key] = el("input", checkbox ? { type: "checkbox", checked: Boolean(settings[key]) } : { type: "number", value: String(settings[key]), min: String(min), max: String(max), required: true });
    return el("label", { class: "setting" }, el("span", {}, name), inputs[key], hint && el("small", {}, hint));
  }), el("div", {}, el("button", { type: "submit", class: "primary" }, "Сохранить")));
  const switches = sources.map((source) => el("label", { class: "setting" }, el("span", {}, source.Name), el("input", {
    type: "checkbox", checked: Boolean(source.IsEnabled),
    onchange: async (event) => {
      const input = event.currentTarget;
      try {
        await api(`sources/${source.Code}`, "POST", { enabled: input.checked });
      } catch (error) {
        input.checked = !input.checked;
        toast(error.message);
      }
    },
  })));
  const mail = state.summary.mail_ready ? `Письма отправляются с адреса ${state.summary.mail_user}` : "Почта не подключена";
  return [
    el("section", { class: "panel" }, el("h2", {}, "Настройки"), el("p", { class: "muted", style: "margin-bottom: 14px" }, mail), form),
    el("section", { class: "panel" }, el("h2", {}, "Анкеты Glorri"),
      el("p", { class: "muted" }, "Расширение для браузера заполняет анкету вашими данными. Проверяете и отправляете её вы."),
      document.documentElement.dataset.extension
        ? el("p", { class: "good" }, "Расширение установлено")
        : el("ol", {}, ["Откройте в Chrome страницу chrome://extensions", "Включите «Режим разработчика»", `Нажмите «Загрузить распакованное расширение» и выберите папку ${profile.extension}`, "Обновите эту страницу"].map((step) => el("li", {}, step))),
      profile.error ? el("p", { class: "bad" }, profile.error)
        : profile.empty.length ? el("p", {}, `В private/profile.json не заполнено: ${profile.empty.join(", ")}`)
          : el("p", { class: "good" }, "Данные для анкет заполнены")),
    el("section", { class: "panel" }, el("h2", { style: "margin-bottom: 12px" }, "Сайты для проверки"), el("div", { class: "settings" }, switches)),
  ];
}

const themeButton = document.getElementById("theme");
function labelTheme() {
  themeButton.textContent = document.documentElement.dataset.theme === "dark" ? "Светлая тема" : "Тёмная тема";
}
themeButton.addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("theme", theme);
  labelTheme();
});
labelTheme();

document.getElementById("run").addEventListener("click", (event) => act(event.currentTarget, async () => {
  await api("run", "POST");
}).then(loadSummary).catch((error) => toast(error.message)));
window.addEventListener("beforeunload", (event) => { if (state.dirty) event.preventDefault(); });

if (location.hash.slice(1) in PAGES) state.page = location.hash.slice(1);
loadSummary().then(renderPage).catch((error) => main.replaceChildren(el("p", { class: "panel bad" }, error.message)));
window.addEventListener("hashchange", () => {
  const page = location.hash.slice(1);
  if (!(page in PAGES) || page === state.page) return;
  openPage(page).then(() => { if (state.page !== page) location.hash = state.page; });
});
setInterval(() => loadSummary().catch(() => {}), 5000);
