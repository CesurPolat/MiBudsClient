<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0"
  xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
  xmlns:sm="http://www.sitemaps.org/schemas/sitemap/0.9">
  <xsl:output method="html" encoding="UTF-8" indent="yes"/>
  <xsl:template match="/">
    <html lang="en">
      <head>
        <meta charset="UTF-8"/>
        <meta name="viewport" content="width=device-width, initial-scale=1"/>
        <title>XML Sitemap</title>
        <style>
          body{margin:0;background:#f8fafc;color:#0f172a;font:16px/1.5 system-ui,sans-serif}
          main{max-width:1100px;margin:auto;padding:48px 24px}h1{margin:0 0 8px;font-size:2rem}
          p{color:#475569;margin:0 0 28px}table{width:100%;border-collapse:collapse;background:white;border-radius:12px;overflow:hidden;box-shadow:0 1px 3px #0002}
          th,td{padding:14px 16px;text-align:left;border-bottom:1px solid #e2e8f0}th{background:#f1f5f9;font-size:.8rem;text-transform:uppercase;letter-spacing:.05em}
          a{color:#2563eb;text-decoration:none}a:hover{text-decoration:underline}tr:last-child td{border:0}@media(max-width:700px){.optional{display:none}}
        </style>
      </head>
      <body>
        <main>
          <h1>XML Sitemap</h1>
          <p><xsl:value-of select="count(sm:urlset/sm:url)"/> URLs</p>
          <table>
            <thead><tr><th>URL</th><th>Last modified</th><th class="optional">Frequency</th><th class="optional">Priority</th></tr></thead>
            <tbody>
              <xsl:for-each select="sm:urlset/sm:url">
                <tr>
                  <td><a href="{sm:loc}"><xsl:value-of select="sm:loc"/></a></td>
                  <td><xsl:value-of select="sm:lastmod"/></td>
                  <td class="optional"><xsl:value-of select="sm:changefreq"/></td>
                  <td class="optional"><xsl:value-of select="sm:priority"/></td>
                </tr>
              </xsl:for-each>
            </tbody>
          </table>
        </main>
      </body>
    </html>
  </xsl:template>
</xsl:stylesheet>
