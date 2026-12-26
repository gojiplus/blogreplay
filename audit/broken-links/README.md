# Broken links · 2004

[Checks](checks.csv) covers 69 distinct external targets from the
[source list](../links.csv). On December 25, 2026, six returned 404 and
three led to the wrong destination. Two of those three returned HTTP 200.
The Berkeley election paper now leads to a general university page,
DeLong’s post to a hosting page and the Rubaiyat site to a domain seller.

Six other targets returned 403, two returned 429 and six had connection or
timeout failures. Retry these before concluding that a page is gone. The
remaining 46 responded without an obvious redirect mismatch. A successful
response says nothing about whether a link belongs in a post.

I used lychee 0.24.2 with three concurrent requests, 15-second timeouts,
private addresses excluded and no retries. I reviewed redirects separately.
