# Delhi NCR · Forecasts and observations

## Where did the forecast peak?

The maps use simple inverse distance weighting and grouped V2 calibration. All four forecasts were issued at 23:00 IST on 21 November 2026. A circle marks the peak grid estimate in each panel. Colours share a common scale across horizons.

![Hourly PM2.5 forecasts at four horizons](pm25.png)

## How uncertain were the estimates?

The second map shows the upper bound minus the lower bound. The average width increased from 158 µg/m³ at one hour to 221 µg/m³ at 24 hours. These are the standard intervals. The separate severe-pollution scenario is excluded.

![Width of the standard prediction intervals at four horizons](uncertainty.png)

The maps use the 15–21 November [spatial backtest](../03-spatial.md) with run ID `3a1f8658da96486fae3a607de838d04b`. The Delhi outline was adapted from [DataMeet](https://projects.datameet.org/maps/states/) via [geoBoundaries](https://www.geoboundaries.org/) (2011, [CC BY 2.5 IN](https://creativecommons.org/licenses/by/2.5/in/)).

## What patterns did the monitors record?

The [annual notebook](../../notebooks/01_air_quality_eda.ipynb) uses December 2025 through November 2026 UTC. It also includes missing data, hourly patterns and high-pollution episodes. The figures below use observations from that archive.

![Monthly median PM2.5 by city](monthly.png)

Nearby stations tended to move together. The relationship persisted after removing monthly means. This motivated testing distance weighting on hidden stations.

![Raw and seasonally adjusted station correlations by distance](distance.png)
