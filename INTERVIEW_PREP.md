# AutoIntel interview preparation — Abram Tobias

## 30-second pitch
AutoIntel is a used-car market research app using a real historical US listing dataset. The pipeline cleaned 295,451 records to 163,150, compared four price regressors on chronological validation, and selected histogram gradient boosting. On 26,097 later listings, retrospective evaluation produced $3,770 MAE and R² 0.730. It shows calibrated price ranges, filters and comparisons, not live deals or guaranteed sale prices.

## Technical prompts to practice
1. **Why chronological splits?** The app should generalize to later postings; random splits can hide temporal drift. Split entire posting dates; deduplicate before partitioning. Missing-VIN relists can still escape exact matching.
2. **Why four models?** Establish a median baseline, test regularized linear assumptions, then two nonlinear ensemble methods. Validation MAE—not the held-out test—selects the winning model.
3. **MAE vs RMSE vs R²?** MAE expresses typical absolute dollar error; RMSE penalizes large misses more; R² gives explained variation relative to predicting the test mean. A large RMSE–MAE gap or price-dependent residuals signals hard subgroups.
4. **What is conformal calibration?** Fit a prediction model on training, use disjoint later calibration residuals to set an empirical radius, then measure coverage on later rows. Predicted-price bands support inference without actual price; calibration refinement was retrospective and needs a future test.
5. **Why not show all scores?** Train/validation/calibration rows are not independent evaluation; a historical listing can be searched without a trustworthy out-of-sample deal score. Flag extreme outliers instead of treating them as guaranteed savings.
6. **What is normalized schema?** Manufacturer, model and location dimensions referenced by listings; separate valuation table for optional predictions; source and metadata preserve provenance. Index lookup and range filter columns. Parameterization prevents SQL injection; sort is whitelisted.
7. **How does deployment stay small?** Precompute and check the read-only snapshot; compress to ~23 MiB and restore in Docker. Environment variables configure optional Postgres. Render free web service runs one process and has cold starts, no paid disk.
8. **What would you improve?** Longer authorized dataset, canonical model/trim, better missing-attribute handling, fresh unseen future evaluation, operational monitoring and usability testing.
9. **How did AI help?** Be accurate: AI assisted implementation and testing. Personally review the ETL rules, read the metrics, reproduce pipeline, make at least one documented independent change, and be ready to debug the app.

## Next learning exercises
- Run one SELECT joining makes/models/listings; compare result to dashboard.
- Try a query with narrow state and body filters and inspect SQL plan.
- Recreate MAE from `actual - predicted` on a holdout, explain why RMSE differs.
- Alter one calibration or filter decision on a branch, justify and test it without selecting on held-out scores.
- Walk through React state and API request from input to displayed card.
