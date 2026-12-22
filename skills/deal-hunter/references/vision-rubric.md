# Native Visual Inspection Rubric

Use this rubric during Step 4 after reading `vision_inbox/manifest.json` and
viewing downloaded photos via your native image-reading tool (`read_file`).

## Inspection procedure

1. Load photos in batches of **4 to 6 images** so fine details remain legible.
2. Check every candidate against:
   - **Authenticity & photo honesty**: real photos of the actual item (flag stock-only renders or blurry low-effort photos hiding key wear areas).
   - **Spec verification**: compare visible labels, size stamps, model numbers, serial plates, or components against the listing title and `warnings`.
   - **Profile checklist**: verify every item in `manifest.vision_checklist`.
   - **Red flags**: reject immediately if any `manifest.vision_red_flags` condition is visible.
3. Inspect backup candidates whenever a top candidate is rejected, targeting
   `manifest.target_verified_count` passing listings.

## Condition grading scale

| Grade | Meaning | Pipeline effect |
| --- | --- | --- |
| `MINT` | Like new, unworn/unused or virtually zero visible wear, all details verified. | Accepted, +5 score |
| `VERY_GOOD` | Light cosmetic wear only, clean structure, specs confirmed. | Accepted, +3 score |
| `GOOD` | Honest normal wear with minor cosmetic flaws, fully functional. | Accepted, -2 score |
| `POOR` | Heavy wear, significant defects, or missing critical components. | Auto-rejected (`score = 0`) |
| `REJECT` | Wrong size/model, broken/damaged, counterfeit indicators, or deceptive photos. | Auto-rejected (`score = 0`) |

## `reviews.json` schema

Write `data/<profile_id>/vision_inbox/reviews.json` as a JSON array. Write
`summary`, `reject_reason`, `detected_issues`, and `verified_specs` in the
profile's `language` so the final report reads naturally for the user.

```json
[
  {
    "source": "olx",
    "listing_id": "123456789",
    "condition_grade": "VERY_GOOD",
    "reject": false,
    "reject_reason": null,
    "summary": "Real photos show intact upper mesh and sharp Vibram lugs with minimal heel wear.",
    "detected_issues": ["No close-up photo of the tongue size label"],
    "verified_specs": "Vibram Megagrip outsole visible; original insoles present",
    "images_hash": "<copy verbatim from manifest.json>"
  },
  {
    "source": "allegro_lokalnie",
    "listing_id": "offer-slug-999",
    "condition_grade": "REJECT",
    "reject": true,
    "reject_reason": "Heel outsole lugs are worn completely smooth and mesh is torn at the forefoot crease.",
    "summary": "Listing describes 'very good condition' but photos reveal worn-out outsole and torn upper.",
    "detected_issues": ["Smooth worn lugs", "Torn forefoot mesh"],
    "verified_specs": "Model matches title, condition contradicts description",
    "images_hash": "<copy verbatim from manifest.json>"
  }
]
```

## Calibration rules

- Never assume a hidden spec is present if no photo shows it; note the missing
  view in `detected_issues` so the user knows what to ask the seller.
- When photos contradict the seller's text (wrong size tag, wrong generation,
  unmentioned cracks or heavy wear), set `condition_grade: "REJECT"` and
  `reject: true` with the exact discrepancy in `reject_reason`.
