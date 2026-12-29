# Main decisions

| Decision | Why |
|---|---|
| Spread is measured minute by minute from tick files, not assumed | Brokers advertise their lowest spreads |
| Stop and target inside the same one-minute candle counts as a loss | The order cannot be known, so assume the worse |
| Entry is filled one minute after the signal candle closes | A person needs time to read it and place the order |
| Every trade closes the same day | No overnight cost or gap risk to model |
| Neither market was tuned again after its locked test | Adjusting until it passes would make the test worthless |
| One tuning rule was changed part-way: if the chosen groups give under 60 training trades, the next group is added | The first Nasdaq run chose groups that almost never agree. The change looks at trade count, not profit, and was made before the Nasdaq locked data was opened. Gold's had already been opened |
| Grades are called "agreement", not quality | On 7,855 tuning trades, the top, middle and low grades did about equally badly |
| A bad verdict stays on screen when the price source changes | Switching data must not hide a failure |
| The weekend re-test can suggest a new version but never switch to it | A person should approve a change of strategy |
| A pattern in past trades is only "watching" until 30 live trades on each side agree | Old data can be searched until something looks good |
| The 24-strategy vote does not filter signals | Past Nasdaq setups it agreed with did worse than the rest, gold went the other way, and neither is clear |
| The unchanged strategy is tested on other markets, with the rules fixed before reading the prices | It is the only fair test available without waiting years for new trades |
| Phone access goes through a private network, with a password on top | The app is never on the public internet |
| Published rules are tested exactly as published, with the way of judging fixed before the run | Adjusting them would turn a fair test into tuning |
| Each new idea gets its own paper account | The original record stays clean |
| Paper trades are measured inside the app, never sent to a broker | The project contains no order code, and a test checks for it |
| The cTrader connection accepts only a view-only key and only a demo account | Price access should never be able to become trading access |
