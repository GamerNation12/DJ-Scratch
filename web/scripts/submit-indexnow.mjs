const site = "https://dj-scratch.is-a-fullstack.dev";
const key = "O61d7d19d4bbf99a6c0ac64160a9c52ea";
const keyLocation = `${site}/${key}.txt`;

const sitemapResponse = await fetch(`${site}/sitemap.xml`);
if (!sitemapResponse.ok) {
  throw new Error(`Sitemap returned HTTP ${sitemapResponse.status}`);
}

const sitemap = await sitemapResponse.text();
const urls = [...sitemap.matchAll(/<loc>(.*?)<\/loc>/g)].map((match) =>
  match[1].replaceAll("&amp;", "&"),
);
if (urls.length === 0) throw new Error("No URLs found in sitemap.xml");
if (urls.some((url) => !url.startsWith(`${site}/`) && url !== site)) {
  throw new Error("Sitemap contains a URL outside the canonical site host");
}

const response = await fetch("https://api.indexnow.org/indexnow", {
  method: "POST",
  headers: { "Content-Type": "application/json; charset=utf-8" },
  body: JSON.stringify({
    host: new URL(site).host,
    key,
    keyLocation,
    urlList: urls,
  }),
});

if (!response.ok) {
  throw new Error(`IndexNow returned HTTP ${response.status}: ${await response.text()}`);
}
console.log(`IndexNow accepted ${urls.length} sitemap URLs (HTTP ${response.status}).`);
