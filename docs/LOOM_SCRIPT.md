# Loom walkthrough outline — RouteShield

**Deliverable:** a 5–10 minute recording in the project owner's own
voice. This outline targets about 8 minutes. It is preparation material;
the recording and accessible Loom link remain pending until completed.

Suggested title: **RouteShield — Weather-Aware Truck Routing**.

Use the deployed revision and its corresponding CI run. Run the main
scenario once before recording so the explanation matches the actual
route count, coverage and result. Speak from the displayed data rather
than memorizing a predetermined outcome.

## 0:00–0:40 — Problem

Show the application and introduce its purpose: compare truck journeys
using forecast weather at estimated checkpoint arrival times, cargo
weight and the assessment's risk rules.

Explain that the preferred route depends on weather along the journey,
not distance alone. Use the assessment's weather-comparison scope;
the application does not certify every physical or legal truck restriction.

## 0:40–2:20 — Plan and compare

Use Scenario A in [DEMO.md](DEMO.md), or a trip you have just checked.

1. Choose each endpoint by explicit place search or a confirmed map pin.
   For the map flow, select **Choose on map**, click/tap a point, then
   **Confirm origin** or **Confirm destination**. You can also pan with
   the keyboard and select **Use map center**; Cancel/Escape keeps the
   prior endpoint.
2. Set a valid future departure, the trip timezone, load and interval.
3. Submit the plan and show the actual result.

If demonstrating **Use my location**, explain that the browser is asked
for one reading after the button is pressed. Review its draft coordinates
and confirm the endpoint. If permission is denied or location is
unavailable, show the displayed message and continue with map/search
selection. Coordinate labels are used without reverse geocoding; choosing
a point does not establish that a road route exists there. Demonstrate
the behavior of the deployed revision, not an unverified device claim.

Narration prompts:

- How many distinct routes returned?
- What proportion of checkpoints has usable arrival-time weather?
- Which routes are eligible for recommendation?
- What provider and vehicle profile does each route use?
- What is the first ranking criterion that distinguishes the winner?

Choose wording that matches the data:

- **Risk decides:** name the differing metric and actual values.
- **Risk ties:** explain that travel time breaks the tie.
- **Only one eligible route:** explain why the others are ineligible.
- **Only one returned route:** acknowledge that an alternative-route
  comparison is unavailable for this input.
- **No eligible route:** show the missing-weather or No Travel reasons.

If route details identify a candidate routed through an intermediate
point, explain that it is a provider-computed detour option. Read the
actual provenance and limitations from the card.

## 2:20–3:40 — Map and forecast

Select a different route and click a checkpoint. Identify the route,
arrival time, weather, cargo weight and the rule explaining its risk.
At a shared endpoint, confirm the popup belongs to the selected route.

Move the slider to another hour and to +48 hours. Explain:

- The frame shows forecast weather at one displayed hour.
- The route recommendation uses a different time at each checkpoint:
  its estimated arrival time.
- The response already includes 49 hourly frames, so slider changes
  do not require another planning request.
- Gray question marks represent Unknown values.
- Displayed-hour coverage and arrival-time coverage are separate.
- The blended layer is a corridor visualization of sampled forecasts,
  not a full-area weather measurement.

## 3:40–5:00 — Risk rules and decisions

Open `backend/planner/risk/engine.py` or the algorithm document.

Explain the maximum-of-factors rule, the strict greater-than cargo
thresholds, and the sustained-wind ranges. At exactly 30,000 or
40,000 lb, the corresponding “greater than” rule does not fire.
No rounding occurs before classification.

Explain the ranking order: Severe miles, High miles, average risk,
then travel time. Explain the documented eligibility decisions:
a No Travel checkpoint or incomplete weather makes a route ineligible.

Point out the implementation interpretation of the written rain/snow
boundaries and the higher-endpoint segment rule. Those decisions are
documented choices, not additional requirements supplied by Spotter.

## 5:00–6:10 — Architecture

Show the repository structure and trace one plan:

Input validation → place resolution → route candidates → checkpoint
sampling and ETAs → forecast matching → risk and ranking → JSON response.

The risk functions are pure Python. The orchestration performs I/O and
depends on changing provider data. React renders the returned decisions.

Show the active deployment files: `vercel.json` and `api/index.py`.
The React build and Django API share an origin; credentials stay on the
server. Use the provider configuration actually enabled in the deployed
revision when naming the geocoding service.

## 6:10–7:10 — Evidence and reliability

Show the CI result for the exact revision being demonstrated. State its
actual test counts if useful; read them from that run.

Highlight two meaningful tests, for example a risk boundary and a
previously failing route/transport case. Explain why they test behavior
rather than just whether a function returns something.

Separate the evidence:

- Unit/component tests use deterministic fixtures and may mock Leaflet.
- Independent desktop checks exercise the real rendered map.
- A phone check is only claimed after it has actually been performed.
- Recorded historical checks are tied to their original revision.

Use first-person verification claims only for checks you personally ran
and can explain. Otherwise describe the recorded review or CI evidence
with its source and date.

## 7:10–8:10 — Limits and delivery

Summarize the limits that affect a decision: provider-dependent
alternatives, any car-profile routes, proportional ETAs, hourly
forecasts and gaps between sampled checkpoints.

If fewer than three distinct routes remain available in some cases,
state that as a limitation against the assessment's three-route target.
Show how the application reports it.

Finish with the repository and hosted URL. Confirm that the final
submission includes the real Loom link and repository access for the
reviewers. Avoid reading a claim of complete delivery while either is
still pending.

## Recording checklist

- [ ] Application connected; map tiles and the main scenario checked.
- [ ] Departure/timezone and actual result reviewed before recording.
- [ ] If showing location selection: draft, confirm/cancel and the actual permission outcome checked; new endpoints require replanning.
- [ ] Demonstrated revision identified and its CI result available.
- [ ] No secrets or private account settings visible.
- [ ] Voice is the owner's explanation, with enough time to follow clicks.
- [ ] Recording lasts 5–10 minutes.
- [ ] Loom visibility and repository access allow the intended assessors in.
- [ ] Final links and exact submitted revision recorded with the submission.
