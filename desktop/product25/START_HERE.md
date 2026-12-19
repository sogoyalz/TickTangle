# TickTangle · Private session explorer

Open index.html in a current desktop browser. Keep the nine HTML files together. They work without a server. This folder contains historical data. Keep it and downloaded CSV files local.

1. Choose a December 2025 session. All dates and times refer to the exchange session in Eastern time.
2. Leave Instrument empty to see all-market activity, or type a ticker. Use the suggestions or a top-ten button. ALL is a ticker. Clearing the field restores the market total.
3. Use the clock, chart or slider to inspect a minute. Busiest minute selects the first maximum. The comparison shows session totals and the same minute across dates. Activity means displayed order updates, not shares traded. A zero is a listed symbol with no updates during that interval. An absent listing produces a blank CSV count.
4. Save comparison CSV exports every minute across all eight dates for the current selection. December 17 is labeled amended. Two pre-open tier revisions were accepted for this exploratory view only.
5. Open the market day for detailed AAPL, MSFT and NVDA minute charts and historical replay. Other instruments open AAPL with a visible notice in the explorer. The selected minute sets the chart cursor. The available recordings are fixed windows starting at 09:31, 12:00 and 15:55. Each includes up to 30,000 selected messages or 30 seconds, whichever comes first.
6. Inside a replay, G opens exact navigation and session-only bookmarks. L starts a message loop. Resting orders are reconstructed from the archive. Simulated worker queues start empty. A recording does not include other instruments or measure production latency.
7. Return to Market day and use the date menu or Session explorer link. Changing files resets playback state. The date links carry only the selected chart symbol and minute.

To verify local integrity from this directory on macOS, run `shasum -a 256 -c SHA256SUMS`. This checks the packaged files against the supplied list. It does not authenticate the provider.
