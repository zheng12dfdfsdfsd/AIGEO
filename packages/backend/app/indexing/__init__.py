"""indexing: 收录文件生成、JSON-LD、sitemap 爬取与复检历史。

- ``generator`` / ``validator``：llms.txt、sitemap.xml、robots.txt；
- ``jsonld``：Article / FAQPage / Organization / BreadcrumbList 生成与结构校验；
- ``sitemap``：同源、限深限量、遵守 robots 的站点爬取；
- ``checks``：收录复检（三类文件 + 关键页面）与历史落库。
"""
