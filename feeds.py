"""新闻源配置。增删源只需要改这个文件。

category 必须是 CATEGORIES 里的键;它只是给 AI 的分类提示,AI 会按内容重新归类。
"""

CATEGORIES = {
    "world": "国际时事",
    "business": "财经市场",
    "tech": "科技与 AI",
    "china": "中国",
    "korea": "韩国",
}

FEEDS = [
    # 国际时事
    {"category": "world", "name": "BBC", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"category": "world", "name": "The Guardian", "url": "https://www.theguardian.com/world/rss"},
    {"category": "world", "name": "NYT", "url": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"},
    {"category": "world", "name": "Al Jazeera", "url": "https://www.aljazeera.com/xml/rss/all.xml"},
    {"category": "world", "name": "NPR", "url": "https://feeds.npr.org/1004/rss.xml"},
    {"category": "world", "name": "France 24", "url": "https://www.france24.com/en/rss"},
    {"category": "world", "name": "DW", "url": "https://rss.dw.com/rdf/rss-en-all"},
    # 财经市场
    {"category": "business", "name": "BBC Business", "url": "https://feeds.bbci.co.uk/news/business/rss.xml"},
    {"category": "business", "name": "CNBC", "url": "https://www.cnbc.com/id/100003114/device/rss/rss.html"},
    {"category": "business", "name": "NYT Business", "url": "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"},
    {"category": "business", "name": "Guardian Business", "url": "https://www.theguardian.com/business/rss"},
    {"category": "business", "name": "MarketWatch", "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories"},
    # 科技与 AI
    {"category": "tech", "name": "The Verge", "url": "https://www.theverge.com/rss/index.xml"},
    {"category": "tech", "name": "Ars Technica", "url": "https://feeds.arstechnica.com/arstechnica/index"},
    {"category": "tech", "name": "TechCrunch", "url": "https://techcrunch.com/feed/"},
    {"category": "tech", "name": "MIT Tech Review", "url": "https://www.technologyreview.com/feed/"},
    {"category": "tech", "name": "Hacker News", "url": "https://hnrss.org/frontpage?points=300"},
    # 中国
    {"category": "china", "name": "BBC 中文", "url": "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml"},
    {"category": "china", "name": "中新网", "url": "https://www.chinanews.com.cn/rss/scroll-news.xml"},
    {"category": "china", "name": "SCMP", "url": "https://www.scmp.com/rss/4/feed"},
    {"category": "china", "name": "RFI 中文", "url": "https://www.rfi.fr/cn/rss"},
    # 韩国
    {"category": "korea", "name": "韩联社", "url": "https://cn.yna.co.kr/RSS/news.xml"},
    {"category": "korea", "name": "Yonhap", "url": "https://en.yna.co.kr/RSS/news.xml"},
    {"category": "korea", "name": "Korea Herald", "url": "https://www.koreaherald.com/rss/newsAll"},
    {"category": "korea", "name": "韩民族日报", "url": "https://www.hani.co.kr/rss/"},
]
