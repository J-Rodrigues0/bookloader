# bookloader

Searches several sites for a book and shows a download button for each file format. Pick a format to see only books that have it: its button comes first and stands out, and the other formats of each book follow. With a Kobo connected to your computer or Android phone, the page can also put books straight onto it. It needs Linux and Python 3.11 or later, and no other packages.

```bash
python3 app.py
```

Open http://127.0.0.1:8081. `/health` returns the version and the number of visits since the app started as JSON. [pi-status](https://github.com/J-Rodrigues0/pi-status) shows the visits in a graph. Searches from the same device within 30 minutes of each other are one visit. The address of the device is only kept in memory for that time, and nothing about the visitor is saved.

| Setting | Default | Purpose |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | Set to `0.0.0.0` to open the page from other devices on your network |
| `PORT` | `8081` | Port to listen on |
| `STATE_DIRECTORY` | none | Folder for the Project Gutenberg book list. Without it, the list is downloaded at every start. On the Pi, systemd sets it |

## Sites

All books are free to download legally, because they are out of copyright in the United States or their authors made them free. Other countries can have other rules.

| Site | Books | Formats |
| --- | --- | --- |
| [Project Gutenberg](https://www.gutenberg.org) | Classics | EPUB, MOBI, AZW3, TXT |
| [Internet Archive](https://archive.org/details/texts) | Old books scanned by libraries | EPUB, PDF, TXT, depending on the book |
| [Wikisource](https://en.wikisource.org) | Classics in English, typed out by volunteers | EPUB |

A book is shown when every word of the search is in its title or author. Wikisource is searched by title only. Files that you download go from the site straight to your browser. Only files for a Kobo go through the Pi, which does not keep them.

Project Gutenberg does not allow programs to search its website, so the app downloads its [catalogue](https://www.gutenberg.org/ebooks/offline_catalogs) once a week and searches that. The other sites are asked at the time of the search. When one does not answer, the page says so and shows the results of the others. Wikisource does this when it gets many requests. Results are remembered for 10 minutes, or for one minute when a site did not answer.

The page shows 5 books at a time, and you can change that to 10, 50 or 100 below the results. Next to it, you can go to the next or previous page, or pick any page. Each site gives at most its 100 best matches.

From the Internet Archive, only library collections are included, because anyone can upload to the others. Books to borrow are left out, and so are books that are less than 95 years old unless they are marked as out of copyright. The EPUB and TXT files are made from the scans by a computer and have reading errors, so prefer the PDF there.

## Load books onto a Kobo

This works on a computer in Brave, Chrome, Edge and similar browsers, and on Android in Chrome 132 or later. The page needs an HTTPS address, such as one from Tailscale, or has to run on the same computer. In Firefox and Safari, in Brave on Android, on iPhones, and at `http://PI:8081`, the page has only the download buttons.

On Android, connect the Kobo with a cable or adapter that lets the phone read USB drives. This has not been tried with a real Kobo yet.

1. In Brave on a computer, open `brave://flags/#file-system-access-api`, set it to **Enabled** and restart Brave. Other browsers don't need this.
2. Connect the Kobo to the computer or phone and tap **Connect** on it.
3. Press **Connect Kobo** on the page, pick the Kobo's drive, usually called `KOBOeReader`, and allow changes.
4. Press **Load to Kobo** next to a book, select the format and press **Load**. The file goes into the `bookloader` folder at the root of the Kobo.
5. Eject the Kobo on the computer or phone before you unplug it. It then adds the books to its library.

The page remembers the drive and notices within a few seconds when you plug in the Kobo or remove it. On a later visit the browser can ask for access again. Choose **Allow on every visit**, if it offers that, to skip the question from then on. Any Kobo works: if yours opens in another place, pick its drive again.

The formats are EPUB, PDF, MOBI and TXT, because [Kobo does not list AZW3](https://help.kobo.com/hc/en-us/articles/360017763713). Project Gutenberg's website is only for people, so the Pi gets its files from the project's [mirror](https://www.gutenberg.org/MIRRORS.ALL).

Some Linux systems, such as Arch and Fedora, open USB drives in `/run/media`, which Chrome refuses. When no drive is picked on Linux, the page shows commands that make the Kobo open in `/media` instead.

## Test

Run the tests with `python3 -m unittest`. They do not contact the sites.

## Deploy to the Pi

Every second, the Pi checks `main` on GitHub. When there is a new version, `deploy/deploy.sh` installs it, restarts the app and checks its health. If the new version does not come up, the Pi goes back to the previous one and waits for the next merge. The Pi only connects out, so your router needs no open ports.

Set it up once, signed in to the Pi with your admin account.

1. Create a key that lets the Pi read this repository, and show its public half:

   ```bash
   sudo apt install -y git
   ssh-keygen -t ed25519 -N "" -C bookloader -f ~/.ssh/bookloader
   cat ~/.ssh/bookloader.pub
   ```

2. [Add that line to GitHub](https://github.com/J-Rodrigues0/bookloader/settings/keys/new) as a deploy key, with **Allow write access** off.
3. Clone the repository and run the setup:

   ```bash
   git clone -c core.sshCommand="ssh -i ~/.ssh/bookloader" git@github.com:J-Rodrigues0/bookloader.git ~/bookloader
   sudo ~/bookloader/deploy/setup.sh ~/.ssh/bookloader
   ```

The app is installed within about a minute. Open the page at `http://PI:8081`, with the Pi's name or address. Anyone on your home network can see it.

On the Pi:

| To | Run |
| --- | --- |
| See recent deployments | `journalctl -u bookloader-watch` |
| Deploy now | `sudo -u bookloader-deploy bookloader-deploy` |
| Try a failed version again | `sudo -u bookloader-deploy bookloader-deploy --retry` |
| Stop checking for changes | `sudo systemctl disable --now bookloader-watch` |
| Change how often it checks | Set `BOOKLOADER_INTERVAL` in `/etc/default/bookloader` (whole seconds), then `sudo systemctl restart bookloader-watch` |

Each check asks only for the newest commit ID, over a connection that stays open. One check a second is well below the 15 Git reads a second per repository that [GitHub recommends as a maximum](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits). When GitHub doesn't answer, the Pi waits longer between checks, up to a minute.

The clone in `~/bookloader` is only for the setup. The running app comes from `/srv/bookloader`, which keeps the previous version ready in case a new one fails.

A merge does not update the installed deploy scripts or services, because those are set up as root. When a change touches `deploy/`, update them by hand:

```bash
git -C ~/bookloader pull
sudo ~/bookloader/deploy/setup.sh
```
