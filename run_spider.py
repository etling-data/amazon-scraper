import argparse

from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings

from amazon_scraper.spiders.amazon_spider import AmazonSpider


def main():
    parser = argparse.ArgumentParser(description="Executa a amazon_spider")
    parser.add_argument(
        "target",
        nargs="?",
        default="lenovo",
        help="Termo de busca e nome da pasta de saída (ex: dell, lenovo)",
    )
    args = parser.parse_args()

    settings = get_project_settings()

    process = CrawlerProcess(settings)
    process.crawl(AmazonSpider, target=args.target)
    process.start()


if __name__ == "__main__":
    main()
