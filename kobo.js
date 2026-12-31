// Loads books onto a Kobo that is connected to the device with this page.
(() => {
  const FOLDER = "bookloader";
  const CHECK_EVERY = 3000;
  const panel = document.querySelector("#kobo");
  const status = panel.querySelector("[role=status]");
  const connect = panel.querySelector("button");
  const help = panel.querySelector("details");
  const buttons = document.querySelectorAll("button.load");

  const android = /Android/.test(navigator.userAgent);

  if (!isSecureContext) return;
  if (!window.showDirectoryPicker) {
    // Brave has the setting only on computers.
    if (navigator.brave && !/Android|Mobile/.test(navigator.userAgent)) {
      panel.hidden = false;
      connect.hidden = true;
      status.textContent = "To load books onto a Kobo, open brave://flags/#file-system-access-api, "
        + "set it to Enabled and restart Brave.";
    }
    return;
  }

  // The browser keeps the picked drive between visits.
  function store(mode, action) {
    return new Promise((resolve, reject) => {
      const opening = indexedDB.open("bookloader", 1);
      opening.onupgradeneeded = () => opening.result.createObjectStore("handles");
      opening.onerror = () => reject(opening.error);
      opening.onsuccess = () => {
        const database = opening.result;
        const request = action(database.transaction("handles", mode).objectStore("handles"));
        request.onsuccess = () => { resolve(request.result); database.close(); };
        request.onerror = () => { reject(request.error); database.close(); };
      };
    });
  }

  let drive = null;  // the picked drive, connected or not
  let connected = false;

  const allowed = async (handle) => await handle.queryPermission({ mode: "readwrite" }) === "granted";

  async function isKobo(handle) {
    try {
      await handle.getDirectoryHandle(".kobo");
      return true;
    } catch {
      return false;
    }
  }

  function show(now, message) {
    connected = now;
    connect.hidden = now;
    if (now) help.hidden = true;
    for (const button of buttons) button.hidden = !now;
    const text = message ?? (now ? "Kobo connected." : "");
    if (status.textContent !== text) status.textContent = text;
  }

  let checking = false;
  async function check() {
    if (!drive || checking || document.hidden) return;
    checking = true;
    try {
      const checked = drive;
      const now = await allowed(checked) && await isKobo(checked);
      // A new pick during the check has its own result.
      if (checked === drive && now !== connected) show(now, now ? undefined : "Kobo not connected.");
    } catch (error) {
      console.log("Can't check the Kobo", error);
    } finally {
      checking = false;
    }
  }

  connect.addEventListener("click", async () => {
    try {
      if (drive && !await allowed(drive)) {
        if (await drive.requestPermission({ mode: "readwrite" }) !== "granted") return;
        if (await isKobo(drive)) return show(true);
        drive = null;
        return show(false, "The Kobo is not where it was. Plug it in, then press the button again to pick its drive.");
      }
      const picked = await showDirectoryPicker({ id: "kobo", mode: "readwrite" });
      if (!await isKobo(picked)) {
        return show(false, "That is not a Kobo. Pick the drive itself, usually called KOBOeReader.");
      }
      drive = picked;
      show(true);
      await store("readwrite", (handles) => handles.put(picked, "drive"));
    } catch (error) {
      console.log("Can't connect the Kobo", error);
      if (connected) return;  // Only remembering it failed.
      // The browser gives the same error for a closed picker and a refused drive.
      show(false, "No drive was picked.");
      help.hidden = android || !/Linux/.test(navigator.userAgent);
    }
  });

  const dialog = document.querySelector("#load");
  const form = dialog.querySelector("form");
  const formats = dialog.querySelector("fieldset");
  const progress = dialog.querySelector("progress");
  const note = dialog.querySelector("[role=status]");
  const [load, cancel] = dialog.querySelectorAll("button");
  let book = null;
  let replace = false;
  let running = null;

  function ready(message = "", action = "Load") {
    replace = action === "Replace";
    note.textContent = message;
    load.textContent = action;
    load.hidden = false;
    cancel.textContent = "Cancel";
    formats.disabled = false;
    progress.hidden = true;
  }

  for (const button of buttons) {
    button.addEventListener("click", () => {
      book = button.dataset;
      dialog.querySelector("h2").textContent = button.closest("li").querySelector("h2").textContent;
      formats.replaceChildren(formats.querySelector("legend"), ...book.formats.split(" ").map((name) => {
        const label = document.createElement("label");
        const input = Object.assign(document.createElement("input"),
          { type: "radio", name: "format", value: name, checked: name === book.selected });
        label.append(input, ` ${name.toUpperCase()}`);
        return label;
      }));
      ready();
      dialog.showModal();
    });
  }
  formats.addEventListener("change", () => ready());
  cancel.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => running?.abort());

  async function download(address, signal) {
    const response = await fetch(address, { signal });
    if (!response.ok) throw new Error(`Status ${response.status}`);
    const size = Number(response.headers.get("Content-Length"));
    const parts = [];
    let received = 0;
    for (const reader = response.body.getReader(); ;) {
      const { done, value } = await reader.read();
      if (done) return new Blob(parts);
      parts.push(value);
      received += value.length;
      if (size) progress.value = received / size;
      note.textContent = `Downloading… ${(received / 1e6).toFixed(1)} MB`;
    }
  }

  async function save(folder, name, data, signal) {
    const file = await folder.getFileHandle(name, { create: true });
    const before = (await file.getFile()).size;
    try {
      // The browser writes to another file, and puts it in place at the end.
      await data.stream().pipeTo(await file.createWritable(), { signal });
    } catch (error) {
      // Remove the empty file made above, or part of a book, which Android can leave.
      // Keep a book that was there before.
      try {
        const { size } = await file.getFile();
        if (!size || size !== before) await folder.removeEntry(name);
      } catch { /* The Kobo is gone. */ }
      throw error;
    }
  }

  async function sizeOf(folder, name) {
    try {
      return (await (await folder.getFileHandle(name)).getFile()).size;
    } catch (error) {
      if (error.name === "NotFoundError") return 0;
      throw error;
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (running) return;
    const format = new FormData(form).get("format");
    const name = `${book.name}.${format}`;
    const mine = running = new AbortController();
    let failure = "The book was not saved. Check that the Kobo is still connected.";
    formats.disabled = true;
    load.hidden = true;
    try {
      const folder = await drive.getDirectoryHandle(FOLDER, { create: true });
      // An empty file is what remains when the Kobo was unplugged during a load.
      if (!replace && await sizeOf(folder, name)) {
        return ready("This book is already on the Kobo.", "Replace");
      }
      progress.hidden = false;
      progress.removeAttribute("value");
      note.textContent = "Waiting for the site…";
      failure = "The site did not deliver the book. Try again later.";
      const data = await download(`${book.file}&format=${format}`, mine.signal);
      failure = "The book was not saved. Check that the Kobo is still connected.";
      progress.removeAttribute("value");
      note.textContent = "Saving on the Kobo…";
      await save(folder, name, data, mine.signal);
      progress.hidden = true;
      note.textContent = `Saved in the ${FOLDER} folder. Eject the Kobo on this device before you unplug it.`;
      cancel.textContent = "Close";
    } catch (error) {
      console.log("Can't load the book", error);
      ready(error.name === "QuotaExceededError" ? "The book was not saved. The Kobo is full." : failure);
    } finally {
      running = null;
    }
  });

  panel.hidden = false;
  setInterval(check, CHECK_EVERY);
  document.addEventListener("visibilitychange", check);
  store("readonly", (handles) => handles.get("drive")).then((saved) => {
    drive ??= saved ?? null;
    return check();
  }).catch((error) => console.log("Can't remember the Kobo", error));
})();
