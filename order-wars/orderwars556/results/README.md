# Results for every trading day

Finished numbers for **61 trading days**, Feb 3 to Apr 30, 2025, regular hours (9:30 to 4:00 New York time). Open [`../index.html`](../index.html) for the interactive version, or [`daily_statistics.csv`](daily_statistics.csv) for Excel.

These are descriptive statistics, not a trading strategy. Brackets are 95% intervals from resampling whole days.

## The days
A **burst** is a move of at least 2.5 NQ points within 5 ms.

![Volatility and bursts](fig1_days.png)

## The old price disappears in milliseconds
After an NQ burst, how often is QQQ's earlier best price still there on Nasdaq? Average of 56 days and 46,935 bursts:

| Reaction time | Old price still there |
|---|---|
| 3 ms | 65% [62, 68] |
| 4 ms | 42% [39, 45] |
| 5 ms | 22% [19, 25] |
| 10 ms | 9% [8, 11] |

Light needs about 3.9 ms from Chicago. The price is often gone sooner, because prices in New Jersey start moving at about the same time.

![Speed](fig2_speed.png)

## The heavier side of the book points to the next move
When at least 90% of the size at QQQ's best prices is on the buy side, the next price change is up 66% of the time. When at least 90% is on the sell side, it is up 35% of the time. The next move is often smaller than the spread, so this is not a profit.

![Book imbalance](fig3_imbalance.png)

## Who moves first depends on the day
We compared nine large stocks with NQ, 3 to 6 ms apart in each direction, about the time light needs to travel between them.

- More volatile half of days: NQ moved first on 28 of 28 days.
- Calmer half: NQ moved first on 18 of 28 days, and the stocks moved first on 10.
- Rank correlation between volatility and NQ moving first: 0.87, over 56 days.

This is correlation. It does not prove that one causes the other. The calm days are also mostly early in the sample.

![Who leads](fig4_who_leads.png)

## What moves together
![Correlation](fig5_correlation.png)

## Every day
Volatility is built from QQQ's 5-minute moves. Messages are in millions. A dash means that file was not usable that day.

| Day | Volatility % | Open to close % | NQ bursts | QQQ first reaction, ms | NQ spread, bps | QQQ spread, bps | NQ messages | QQQ messages |
|---|---|---|---|---|---|---|---|---|
| Feb 3 | 1.45 | 0.9 | 675 | 3.1 | 0.37 | 0.75 | 7.5 | 4.0 |
| Feb 4 | 0.73 | 1.1 | 106 | 3.9 | 0.26 | 0.51 | 4.4 | 2.7 |
| Feb 5 | 0.63 | 1.0 | 87 | 3.9 | 0.24 | 0.49 | 4.4 | 2.5 |
| Feb 6 | 0.64 | 0.4 | 60 | 4.0 | 0.24 | 0.45 | 4.3 | 1.9 |
| Feb 7 | 1.38 | -1.4 | 491 | 3.0 | 0.32 | 0.61 | 7.0 | 4.0 |
| Feb 10 | 0.41 | 0.4 | 38 | 4.2 | 0.23 | 0.41 | 3.5 | 1.7 |
| Feb 11 | 0.57 | 0.4 | 66 | 4.1 | 0.24 | 0.53 | 3.7 | 2.0 |
| Feb 12 | 0.80 | 1.2 | 100 | 4.0 | 0.25 | 0.52 | 4.8 | 2.6 |
| Feb 13 | 0.80 | 1.1 | 170 | 3.3 | 0.25 | 0.52 | 4.7 | 2.6 |
| Feb 14 | 0.44 | 0.4 | 28 | 4.4 | 0.22 | 0.44 | 4.0 | 1.7 |
| Feb 18 | 0.66 | -0.1 | 36 | 4.7 | 0.22 | 0.42 | 4.7 | 2.1 |
| Feb 19 | 0.54 | 0.2 | 32 | 4.1 | 0.21 | 0.40 | 4.6 | 2.0 |
| Feb 20 | 0.79 | -0.3 | 88 | 4.5 | 0.22 | 0.45 | 5.8 | 2.8 |
| Feb 21 | 0.81 | -2.3 | 167 | 4.0 | 0.24 | 0.45 | 7.8 | 4.4 |
| Feb 24 | 1.05 | -1.5 | 93 | 4.0 | 0.26 | 0.50 | 7.7 | 4.5 |
| Feb 25 | 1.23 | -1.1 | 149 | 3.8 | 0.29 | 0.60 | 9.2 | 5.8 |
| Feb 26 | 0.92 | -0.2 | 178 | 4.0 | 0.30 | 0.59 | 7.4 | 4.8 |
| Feb 27 | 1.51 | -3.4 | – | – | – | 0.70 | – | 6.1 |
| Feb 28 | 1.71 | 1.6 | – | – | – | 0.71 | – | 6.1 |
| Mar 3 | 1.66 | -2.8 | 622 | 2.2 | 0.37 | 0.77 | 10.6 | 6.5 |
| Mar 4 | 1.66 | 0.3 | 815 | 2.2 | 0.43 | 0.74 | 11.3 | 7.2 |
| Mar 5 | 1.64 | 1.2 | 828 | 2.3 | 0.41 | 0.80 | 10.3 | 6.3 |
| Mar 6 | 1.65 | -1.1 | 584 | 3.0 | 0.47 | 0.79 | 9.5 | 5.6 |
| Mar 7 | 1.95 | 0.9 | 680 | 2.1 | 0.49 | 0.76 | 9.1 | 6.7 |
| Mar 10 | 1.72 | -2.1 | 486 | 3.6 | 0.51 | 0.69 | 8.1 | 6.0 |
| Mar 11 | 2.30 | -0.1 | 950 | 2.7 | 0.66 | 0.85 | 8.5 | 6.5 |
| Mar 12 | 1.45 | -0.4 | 381 | 3.1 | 0.46 | 0.75 | 7.4 | 5.3 |
| Mar 13 | 1.55 | -1.6 | 298 | 2.9 | 0.45 | 0.76 | 8.2 | 5.2 |
| Mar 14 | 1.03 | 1.2 | 190 | 3.2 | 0.35 | 0.62 | 8.1 | 4.1 |
| Mar 17 | 1.10 | 0.6 | 93 | 3.0 | 0.40 | 0.69 | 5.7 | 4.2 |
| Mar 18 | 1.17 | -1.0 | 211 | 3.7 | 0.39 | 0.69 | 6.7 | 4.1 |
| Mar 19 | 1.21 | 0.8 | 388 | 3.8 | 0.41 | 0.67 | 5.2 | 3.5 |
| Mar 20 | 1.23 | 0.5 | 119 | 4.0 | 0.36 | 0.63 | 5.8 | 3.7 |
| Mar 21 | 0.99 | 1.5 | 129 | 3.8 | 0.35 | 0.57 | 6.3 | 5.1 |
| Mar 24 | 0.63 | 0.6 | 102 | 3.8 | 0.27 | 0.42 | 4.8 | 2.6 |
| Mar 25 | 0.52 | 0.4 | 35 | 3.5 | 0.26 | 0.52 | 4.7 | 1.9 |
| Mar 26 | 0.82 | -1.6 | 92 | 2.6 | 0.28 | 0.53 | 6.9 | 3.1 |
| Mar 27 | 1.07 | -0.2 | 102 | 3.4 | 0.30 | 0.55 | 7.8 | 3.1 |
| Mar 28 | 1.06 | -2.2 | 119 | 3.1 | 0.30 | 0.51 | 8.1 | 3.4 |
| Mar 31 | 1.62 | 1.5 | 118 | 3.4 | 0.33 | 0.58 | 10.5 | 5.9 |
| Apr 1 | 1.17 | 1.1 | 204 | 3.5 | 0.32 | 0.60 | 10.6 | 4.9 |
| Apr 2 | 1.42 | 2.2 | 118 | 3.0 | 0.32 | 0.63 | 10.5 | 6.1 |
| Apr 3 | 1.54 | -1.2 | 434 | 2.6 | 0.40 | 0.69 | 10.8 | 7.9 |
| Apr 4 | 3.25 | -3.4 | – | – | – | 0.88 | – | 11.4 |
| Apr 7 | 6.94 | 3.8 | 22,362 | 2.0 | 1.78 | 1.31 | 10.7 | 12.6 |
| Apr 8 | 3.14 | -5.0 | – | – | – | 1.03 | – | 13.4 |
| Apr 9 | 4.98 | 12.0 | – | – | – | 1.61 | – | 10.0 |
| Apr 10 | 3.69 | -1.6 | 5,883 | 2.2 | 0.84 | 1.43 | 14.8 | 9.3 |
| Apr 11 | 2.12 | 2.1 | 2,854 | 2.0 | 0.70 | 1.08 | 10.9 | 9.5 |
| Apr 14 | 1.69 | -1.5 | 678 | 2.7 | 0.53 | 0.97 | 8.6 | 5.3 |
| Apr 15 | 1.30 | -0.1 | 402 | 3.5 | 0.40 | 0.89 | 6.9 | 3.9 |
| Apr 16 | 1.63 | -1.1 | 506 | 3.7 | 0.42 | 0.83 | 7.8 | 4.2 |
| Apr 17 | 1.39 | -0.7 | 506 | 1.9 | 0.43 | 0.88 | 8.1 | 5.5 |
| Apr 21 | 1.07 | -1.1 | 170 | 3.2 | 0.42 | 0.86 | 5.1 | 3.2 |
| Apr 22 | 1.32 | 1.3 | 312 | 2.7 | 0.39 | 0.73 | 7.0 | 4.3 |
| Apr 23 | 1.47 | -0.8 | 1,528 | 2.5 | 0.49 | 1.01 | 9.0 | 5.4 |
| Apr 24 | 0.91 | 2.3 | 196 | 3.9 | 0.37 | 0.66 | 5.5 | 3.6 |
| Apr 25 | 1.08 | 1.2 | 280 | 3.8 | 0.38 | 0.64 | 6.3 | 4.1 |
| Apr 28 | 1.21 | -0.1 | 113 | 3.8 | 0.35 | 0.69 | 5.9 | 3.7 |
| Apr 29 | 1.03 | 1.1 | 161 | 3.6 | 0.33 | 0.68 | 6.5 | 3.3 |
| Apr 30 | 1.31 | 1.8 | 322 | 2.6 | 0.37 | 0.72 | 8.1 | 5.5 |
