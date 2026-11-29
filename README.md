# IPL Match Predictor

Pick two IPL teams and a venue. The app estimates pre-match win probabilities with logistic regression and shows recent form, venue results, and head-to-head results. The preview workflow uses the strongest model factor to explain the estimate. If a Gemini key is configured and the leading factor has enough match history, Gemini writes a short preview from those stats. Missing credentials, sparse evidence, and provider errors use the statistical preview.

## Run with Docker

```bash
docker build -t ipl-predictor .
docker run --rm -p 8000:8000 ipl-predictor
```

Open [http://localhost:8000](http://localhost:8000). API docs are at [http://localhost:8000/docs](http://localhost:8000/docs).

To enable Gemini locally, create an ignored `.env` file with `GEMINI_API_KEY=your-key` and optionally set `GEMINI_MODEL=gemini-4-hydrogen`. Add `--env-file .env` before the image name in the run command. Keep the key out of Git.

## Push to GitHub

Extract the ZIP and open the extracted repository folder in Git Bash. Keep the hidden `.github` directory at the repository root. For a new, empty GitHub repository:

```bash
git init -b main
git add .
git commit -m "Add IPL predictor and CI/CD"
git remote add origin https://github.com/YOUR-OWNER/YOUR-REPO.git
git push -u origin main
```

Open **Actions → IPL Predictor CI/CD**. Pushes to `main` and pull requests targeting `main` build the image, test the predictor inside it, and check the live container. Successful runs on `main` publish that same tested image to Docker Hub with `latest` and commit-SHA tags. Once `AWS_ROLE_ARN` is configured, they also upload it to Amazon ECR and deploy its digest to EC2.

To enable Docker Hub publishing, create a Docker Hub access token with write access and add these GitHub Actions settings:

| Setting | Type | Value |
| --- | --- | --- |
| `DOCKERHUB_USERNAME` | Repository secret | Your Docker Hub username |
| `DOCKERHUB_TOKEN` | Repository secret | The Docker Hub access token |
| `DOCKERHUB_REPOSITORY` | Repository variable (optional) | Repository name; defaults to `ipl-predictor` |

By default, the image is `your-dockerhub-username/ipl-predictor`, tagged as `latest` and with the full commit SHA.
CI does not need a Gemini key: provider calls are mocked in unit tests, and the HTTP smoke test verifies the unauthenticated analyst response.

## One-time AWS configuration

1. Create a private ECR repository such as `ipl-predictor`. Use the same region for ECR and EC2.
2. Launch an **x86_64 Amazon Linux 2023** EC2 instance. Attach an instance profile with `AmazonSSMManagedInstanceCore` and ECR pull access, such as `AmazonEC2ContainerRegistryReadOnly`. Ensure the instance can reach SSM and ECR. Allow inbound TCP 8000 from your IP for direct testing. Use Session Manager for administration.
3. In a Session Manager shell, install and start Docker, then verify the AWS CLI and agent:

   ```bash
   sudo dnf install -y docker
   sudo systemctl enable --now docker
   sudo systemctl status amazon-ssm-agent --no-pager
   aws --version
   ```

4. In IAM, configure [GitHub's OIDC provider and an AWS role](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws). Use provider `https://token.actions.githubusercontent.com`, audience `sts.amazonaws.com`, and restrict the role trust subject to exactly `repo:YOUR-OWNER/YOUR-REPO:ref:refs/heads/main`. Grant this role the following actions:

   | Scope | Actions |
   | --- | --- |
   | All resources | `ecr:GetAuthorizationToken`, `ssm:GetCommandInvocation` |
   | Your ECR repository ARN | `ecr:BatchCheckLayerAvailability`, `ecr:InitiateLayerUpload`, `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, `ecr:PutImage`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` |
   | Target EC2 instance ARN and `arn:aws:ssm:REGION::document/AWS-RunShellScript` | `ssm:SendCommand` |

5. In GitHub, open **Settings → Secrets and variables → Actions → Variables** and add:

   | Repository variable | Example |
   | --- | --- |
   | `AWS_ROLE_ARN` | `arn:aws:iam::123456789012:role/GitHubIPLPredictor` |
   | `AWS_REGION` | `ap-south-1` |
   | `ECR_REPOSITORY` | `ipl-predictor` |
   | `EC2_INSTANCE_ID` | `i-0123456789abcdef0` |

6. To enable Gemini on EC2, use `sudo install -d -m 700 /etc/ipl-predictor`, then `sudo install -m 600 /dev/null /etc/ipl-predictor/app.env` **on initial creation**. Edit that file with `sudoedit` and set `GEMINI_API_KEY=your-key`. The app can run with the statistical preview alone.
7. Push to `main` or select **Run workflow** with `main` selected. After deployment, open `http://EC2-PUBLIC-IP:8000` from an allowed IP. The single-instance deploy briefly stops the previous container and restores it if the new container fails its health check. To see its logs from the instance, run `sudo docker logs --tail 100 ipl-predictor`.

## Data and evaluation

`data/matches.csv` contains match-level data derived from [Cricsheet's IPL JSON archive](https://cricsheet.org/downloads/ipl_json.zip) and includes results through 31 May 2026. The package excludes matches without a winner and matches decided by a revised-target method. Some franchise names were normalized. The [Open Data Commons Attribution License](data/LICENSE.txt) is included.

The model trains from bundled data when the service starts. Training features only use results from earlier days. `/api/evaluation` reports log loss, Brier score, and calibration buckets for the preceding calendar-year holdout, with a 50/50 log-loss baseline. During holdout scoring, outcomes from earlier match days can inform later matches. The served model then uses all bundled results. Estimates are conditional on one of the two teams winning. The app uses historical team results and has no live lineup, weather, or toss inputs.

To update the data, download the IPL archive and run:

```bash
python scripts/import_matches.py /path/to/ipl_json.zip
```

## Version 2 upgrade

For an existing checkout, extract this ZIP over the repository files, preserve your
`.git` directory, and commit the changes. Existing GitHub AWS variables and the
optional EC2 Gemini key file can be reused. The EC2 host now needs **Docker Compose
v2.24 or newer**. Confirm it with `sudo docker compose version` before pushing.
Use a Compose v2 plugin installed for all users so Systems Manager can run it.
EC2 needs outbound access to pull the Prometheus and Grafana images from Docker Hub.

### Run and test the full stack

```bash
docker compose up --build -d
docker compose ps
curl -fsS http://localhost:8000/health
python scripts/test_http.py
```

| URL | What to test |
| --- | --- |
| [App](http://localhost:8000) | Pick teams and a venue, run a prediction, then enter the toss winner and decision to compare estimates. |
| [App](http://localhost:8000) | Ask “What is their recent form?” or “How have they done at this venue?” View the evidence names beside the answer. |
| [Model performance](http://localhost:8000/#season) | Select a season and compare log loss, Brier score, and calibration for the pre-toss, post-toss, and 50/50 models. |
| [Prometheus targets](http://localhost:9090/targets) | Confirm the `ipl-predictor` target is up. |
| [Grafana](http://localhost:3000) | Sign in with the initial `admin` / `admin`, set a new password, then open the provisioned **IPL Predictor** dashboard. Generate a few app requests and wait for two scrapes. |

A local `.env` file with a valid `GEMINI_API_KEY` enables the match analyst. `GEMINI_MODEL` selects the Gemini model for previews and the analyst. The analyst requires Gemini and returns an HTTP error if the key is missing or the provider request fails; it does not switch to hardcoded or offline answers. Successful responses identify which tools supplied evidence.

Gemini API keys are available from [Google AI Studio](https://aistudio.google.com/apikey). Temporary Gemini overload, rate-limit, and connection-timeout errors are retried up to two times. Provider error details are displayed when Gemini includes them in its response.

The EC2 workflow installs the monitoring configuration under `/opt/ipl-predictor`
and manages Prometheus and Grafana with Compose. The API container joins the same
Docker network. Grafana and Prometheus bind to EC2 loopback. Use Session Manager
local port forwarding for ports 3000 and 9090 if you need remote dashboard access.
The deployment checks the API's `/health` and `/metrics` endpoints before retaining
the new app container. GitHub CI also checks Prometheus target status and the
provisioned Grafana dashboard. Local `docker compose down` stops services and keeps
monitoring volumes.

The toss model adds historical toss winner and first-innings batting team as
inputs. Season comparisons train only on earlier seasons and compare both models
on the same matches with known toss data. The calibration chart uses 10-point
probability buckets. The estimates are for demonstration and their accuracy
varies across seasons.

## Version 3 player analyst

Select two teams and a venue, then use **Ask the match analyst**. Try:

- Who has scored the most runs when these teams played against each other?
- Who took the most wickets at this venue?
- Who hit the most sixes against each other in 2025?
- Who could be a top run-scorer in their next match?

With `GEMINI_API_KEY`, Gemini chooses tools and structured parameters. FastAPI executes
the read-only tools against the bundled dataset and returns the results to Gemini
for the answer. Player tools support runs, bowler-credited wickets, boundaries,
highest innings scores, and batting strike rate (minimum 30 balls). They can
filter by season, player, selected side, matchup, venue, or recent team form.
Leaderboard tables show the evidence. The agent selects and executes tools
when the available datasets can answer; other IPL history questions are
answered directly by the model without a locally hardcoded champions list.

Future player questions use historical form and matchup evidence for a
qualitative shortlist. The app has no live lineups or trained player probability
model. The existing team win forecasts still use logistic regression.

The player innings data is aggregated from the same Cricsheet IPL archive under
the included data license. It covers regulation deliveries only, including
available innings from matches with no result. Each row is tied to the player's
team in that match, and franchise aliases use the same mapping as the team model.
To refresh both datasets from the same snapshot:

```bash
python scripts/import_matches.py /path/to/ipl_json.zip
python scripts/import_players.py /path/to/ipl_json.zip
```
