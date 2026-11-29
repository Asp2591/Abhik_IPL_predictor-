# Sportmonks IPL data update

Extract this patch into the root of **IPL Predictor v3**, keeping the directory
structure. It adds live fixture lookups and current provider scorecards to the
match analyst. Historical IPL leaderboards still use the bundled data.

1. Get a Cricket API token with access to the IPL. Find the league ID in the
   [leagues endpoint](https://docs.sportmonks.com/v2/cricket-api/our-api/leagues/get-all-leagues),
   then list seasons with `GET /api/v2.0/seasons?filter[league_id]=YOUR_IPL_LEAGUE_ID`.
   Use the provider's numeric season **IDs**, which differ from calendar years.
   Configure up to three IDs covering the completed and upcoming seasons you
   need. An upcoming match can only be found once the provider lists it.
2. Add these settings to your existing local `.env`. Keep your actual keys out
   of Git.

   ```dotenv
   GEMINI_API_KEY=your_gemini_key
   SPORTMONKS_API_TOKEN=your_sportmonks_cricket_token
   SPORTMONKS_IPL_SEASON_IDS=replace_with_numeric_ids_separated_by_commas
   ```

3. Run `docker compose up -d --build --force-recreate app`, open
   [the app](http://localhost:8000), select two IPL teams, and ask:
   - “When do these teams play each other next?”
   - “Who top-scored in their last match?”
   - “Show the scorecards from their last three meetings.”
4. In `POST /api/analyst` at [the API docs](http://localhost:8000/docs), verify
   that `source` is `gemini` and that `evidence.ipl_fixtures` has
   `source: Sportmonks` and `status: ok`. `no_match` means none of the configured
   seasons returned a matching fixture. The analyst requires a working Gemini
   request to select and call the fixture tool; it does not fall back to local
   question matching when Gemini is unavailable.

For EC2, add the settings to the existing `/etc/ipl-predictor/app.env` and
push the patch to `main`. Tests mock provider calls and require no keys.
The provider's [fixtures API](https://docs.sportmonks.com/v2/cricket-api/our-api/fixtures/get-all-fixtures)
and [fixture details](https://docs.sportmonks.com/v2/cricket-api/our-api/fixtures/get-fixture-by-id)
supply the schedule, scorecards, and listed players.
