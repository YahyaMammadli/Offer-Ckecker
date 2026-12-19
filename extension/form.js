const OfferForm = (() => {
  const pause = (time) => new Promise((resolve) => setTimeout(resolve, time));
  const normal = (text) => String(text).toLocaleLowerCase("az").replace(/\s+/g, " ").trim();

  async function waitFor(find, time) {
    const end = Date.now() + time;
    for (;;) {
      const found = find();
      if (found) return found;
      if (Date.now() >= end) return null;
      await pause(100);
    }
  }

  function control(name) {
    const nodes = [...document.querySelectorAll(`input[name="${CSS.escape(name)}"], textarea[name="${CSS.escape(name)}"]`)];
    if (!nodes.length) return null;
    const hidden = nodes.find((node) => node.type === "hidden");
    if (!hidden) return { kind: nodes[0].type === "checkbox" ? "checkbox" : "text", node: nodes[0] };
    const file = hidden.parentElement.querySelector("input[type=file]");
    if (file) return { kind: "file", node: file, hidden };
    const node = hidden.parentElement.querySelector("input:not([type=hidden])");
    if (!node) return null;
    return { kind: node.getAttribute("aria-haspopup") === "listbox" ? "list" : "date", node, hidden };
  }

  function write(node, value) {
    const prototype = node instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, "value").set.call(node, value);
    node.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function option(node, value) {
    const box = document.getElementById(node.getAttribute("aria-controls"));
    const options = box ? [...box.querySelectorAll("[role=option]")] : [];
    return options.find((item) => item.getAttribute("value") === value)
      || options.find((item) => normal(item.textContent) === normal(value));
  }

  async function choose(node, value) {
    node.focus();
    node.click();
    let found = await waitFor(() => option(node, value), 1000);
    if (!found && !node.readOnly) {
      write(node, value);
      found = await waitFor(() => option(node, value), 4000);
      if (!found) write(node, "");
    }
    if (found) found.click();
    node.blur();
    await pause(50);
  }

  const hasText = (value) => Boolean(value) && !value.includes("__");
  const isEmpty = ({ kind, node, hidden }) => (kind === "checkbox" ? !node.checked : !hasText((hidden || node).value));

  async function set(name, value) {
    const target = control(name);
    if (!target || target.kind === "file" || target.node.disabled || !isEmpty(target)) return null;
    if (target.kind === "list") await choose(target.node, value);
    else if (target.kind === "checkbox") target.node.click();
    else if (target.kind === "date") {
      target.node.focus();
      write(target.node, value);
      await pause(30);
      target.node.blur();
    } else write(target.node, value);
    await pause(30);
    const result = control(name);
    return Boolean(result && !isEmpty(result));
  }

  async function addRows(group, count) {
    const row = (index) => document.querySelector(`[name^="${group}.${index}."]`);
    if (!row(0)) return;
    for (let index = 1; index < count; index += 1) {
      if (row(index)) continue;
      let box = row(index - 1).parentElement;
      while (box && !box.querySelector(".justify-end button[type=button]")) box = box.parentElement;
      if (!box) return;
      box.querySelector(".justify-end button[type=button]").click();
      if (!await waitFor(() => row(index), 1500)) return;
    }
  }

  const labels = () => [...document.querySelectorAll("form [class*=InputWrapper-label]")];
  const labelText = (node) => node.textContent.replace(/\*\s*$/, "").replace(/\s+/g, " ").trim();
  const inputs = (label) => [...label.parentElement.querySelectorAll("input:not([type=file]), textarea")];
  const filled = (node) => (["radio", "checkbox"].includes(node.type) ? node.checked : hasText(node.value));

  async function reply({ question, answer }) {
    const label = labels().find((node) => /^\d+\.\s/.test(labelText(node)) && normal(labelText(node)).includes(normal(question)));
    if (!label) return null;
    const nodes = inputs(label);
    if (!nodes.length || nodes.some(filled)) return null;
    const wanted = [answer].flat().map(String);
    if (["radio", "checkbox"].includes(nodes[0].type)) {
      for (const value of wanted) {
        nodes.find((node) => node.value === value || [...(node.labels || [])].some((item) => normal(item.textContent) === normal(value)))?.click();
      }
    } else {
      write(nodes[0], wanted.join(", "));
    }
    await pause(50);
    return inputs(label).some(filled);
  }

  async function attach(file) {
    const target = control("resume");
    if (!target || target.kind !== "file" || !isEmpty(target)) return null;
    const transfer = new DataTransfer();
    transfer.items.add(file);
    target.node.files = transfer.files;
    target.node.dispatchEvent(new Event("change", { bubbles: true }));
    return Boolean(await waitFor(() => control("resume")?.hidden?.value, 20000));
  }

  async function fill(data) {
    for (const [group, count] of Object.entries(data.rows)) await addRows(group, count);
    const results = [];
    for (const [name, value] of Object.entries(data.fields)) results.push(await set(name, value));
    for (const item of data.answers) results.push(await reply(item));
    return results.filter(Boolean).length;
  }

  function missing() {
    return labels().filter((label) => label.dataset.required === "true" && !inputs(label).some(filled)).map(labelText);
  }

  function step() {
    const names = [...document.querySelectorAll("form input[name], form textarea[name]")].map((node) => node.name.split(".")[0]);
    return [...new Set(names)].join();
  }

  const needsResume = () => {
    const target = control("resume");
    return Boolean(target && target.kind === "file" && isEmpty(target));
  };

  return { fill, attach, missing, step, needsResume };
})();
