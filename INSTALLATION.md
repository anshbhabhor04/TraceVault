# TraceVault 2.0 installation guide

Use this guide to install TraceVault locally for training. It starts a web app, a background worker, PostgreSQL and Redis on your computer. Use synthetic data only. The default installation stores files locally and includes sample cases.

## 1. Prepare your computer

| System | Install | Open commands in |
| --- | --- | --- |
| Windows 10 or 11 | [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with Linux containers and [Git for Windows](https://git-scm.com/download/win) | Git Bash |
| macOS | [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) for your Mac's processor | Terminal |
| Linux | [Docker Engine](https://docs.docker.com/engine/install/), [Compose plugin](https://docs.docker.com/compose/install/linux/) and OpenSSL | Terminal |

Start Docker Desktop or the Docker service. Internet access is needed for the initial build. Leave several GB free in Docker's storage area, plus space for any files you import. Docker supplies Python, Node.js, the database and the other application dependencies.

Run the following commands. Docker should report both Client and Server versions. The other two commands should also print version numbers.

```sh
docker version
docker compose version
openssl version
```

## 2. Extract and start TraceVault

On [GitHub](https://github.com/dead048/TraceVault), choose **Code → Download ZIP** and extract it into a private folder, or run `git clone https://github.com/dead048/TraceVault.git`. Open the extracted or cloned directory containing `start.sh`, `docker-compose.yml`, `backend` and `frontend`.

- On Windows, right-click inside that folder and select **Open Git Bash here**. Windows 11 may put it under **Show more options**.
- On macOS or Linux, type `cd ` in Terminal, drag the folder into the window and press Enter.

Run these commands from that folder. The first command should list both files.

```sh
ls start.sh docker-compose.yml
sh ./start.sh -d
docker compose ps
```

On first startup, the launcher generates a private `.env` file containing random credentials. Docker then builds the app, initializes the database and imports training cases. The first run may take several minutes. Wait for **db**, **redis** and **web** to show healthy and **worker** to show running. Run `docker compose ps` again to refresh the status.

## 3. Sign in

1. Open [http://localhost:3000](http://localhost:3000) on the same computer.
2. Use **admin@tracevault.local** as the email address.
3. Open the hidden `.env` file locally, or run the command below in a private terminal. Copy only the value after the equals sign. Avoid sharing the screen or saving a screenshot of the password.

```sh
grep '^ADMIN_PASSWORD=' .env
```

Change the password under **Profile**. After changing it, use the new password. Editing `ADMIN_PASSWORD` in the file does not reset an existing account. Keep the original `.env` secure and backed up because it also holds the application encryption key and database credentials.

## 4. Check the complete workflow

1. Select **New case**, name it **Installation check**, and enter **Synthetic training data only** in Legal authorization. Create the case.
2. Open **View devices → Register device**. Enter a name, choose **Simulator** and register it.
3. Select **Test connection**, choose **system.log**, then **Start acquisition**. Wait for **Complete**.
4. In **Logs**, find **Repeated failed logins** and open the linked record. In **Integrity**, click **Verify all evidence**. Expect one verified original.
5. Open **Reports → New report**, generate a PDF and download it. Check that it opens and identifies your case.

This verifies the local training workflow. Physical media, real devices, live network capture and immutable storage require separate setup and validation. See `OPERATIONS.md` and `VALIDATION.md` inside the project before planning professional use.

## 5. Stop and restart

Run these from the same project directory. Wait for any acquisitions or reports to finish before stopping.

| Task | Command |
| --- | --- |
| Stop services and keep data | `docker compose stop` |
| Start stopped services | `docker compose start` |
| Restore services after a normal Compose shutdown | `docker compose up -d` |
| Check service status | `docker compose ps -a` |
| View recent startup or job errors | `docker compose logs --tail=80 web worker` |

**Do not use `docker compose down -v` to troubleshoot.** It can delete the database and evidence volumes. Preserve the project folder name, `.env` and both volumes. A copy of the source ZIP alone does not back up cases.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Docker cannot connect | Start Docker Desktop or the Docker service, wait for it to finish starting, then run `docker version` again. |
| `sh` or `openssl` missing on Windows | Open Git Bash from Git for Windows and rerun the checks there. |
| Cannot find `start.sh` | Go into the extracted folder that also contains `docker-compose.yml`. Some ZIP tools create an extra parent folder. |
| Port 3000 is in use | In `docker-compose.yml`, change `127.0.0.1:3000:3000` to `127.0.0.1:3001:3000`. Run `sh ./start.sh -d` again and open http://localhost:3001. |
| No space left on device | Check `docker system df` and the disk space available to Docker. Increase Docker's storage allocation, then rerun the launcher. The alternative build is in `README.md`. |
| Page will not load | Check `docker compose ps -a` and `docker compose logs --tail=80 web db`. The local service uses HTTP. |
| Acquisition stays queued | Check that the worker and Redis are running. Read `docker compose logs --tail=80 worker redis` before retrying. |
| Sign-in fails | Confirm the email and current password. The generated password applies only to the initial admin account. After repeated failures, wait five minutes before retrying. |

## Verification scope

The launcher generated and preserved credentials in a clean extraction on Linux, and Docker Compose validated the four service definitions. A complete four-container start could not be verified in the build workspace because Docker ran out of storage. The browser workflow was tested with Docker-hosted PostgreSQL and Redis and a host-based API and worker. Windows and macOS installation steps were not run here.
