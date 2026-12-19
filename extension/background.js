const PROGRAM = "http://localhost:8600/api/";

async function request(path) {
  let response;
  try {
    response = await fetch(PROGRAM + path, { headers: { "X-Offer-Checker": "1" } });
  } catch {
    throw new Error("Запустите Offer Checker и нажмите ещё раз");
  }
  if (response.ok) return response;
  const { detail } = await response.json().catch(() => ({}));
  throw new Error(typeof detail === "string" ? detail : "Программа вернула ошибку");
}

async function answer(message) {
  if (message.type === "data") {
    return (await request(`form-data?url=${encodeURIComponent(message.url)}`)).json();
  }
  if (message.type === "resume") {
    const bytes = new Uint8Array(await (await request(`applications/${Number(message.id)}/resume.pdf`)).arrayBuffer());
    let text = "";
    for (let start = 0; start < bytes.length; start += 8192) text += String.fromCharCode(...bytes.subarray(start, start + 8192));
    return btoa(text);
  }
  throw new Error("Неизвестный запрос");
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  answer(message).then((result) => reply({ result }), (error) => reply({ error: error.message }));
  return true;
});
