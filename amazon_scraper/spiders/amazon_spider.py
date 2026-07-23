import json
import logging
from pathlib import Path

from fake_useragent import UserAgent
import scrapy
from scrapy.utils.project import get_project_settings

from amazon_scraper.spiders.amazon_parser import AmazonParser


class AmazonSpider(scrapy.Spider):
    name = "amazon_spider"
    allowed_domains = ["amazon.com"]
    handle_httpstatus_list = [503]

    def __init__(self, target="lenovo", *args, **kwargs):
        super().__init__(*args, **kwargs)

        if kwargs.get("target"):
            target = kwargs["target"]

        self.target = str(target).strip()
        if not self.target:
            raise ValueError(
                "O parâmetro 'target' é obrigatório. "
                "Use: python run_spider.py dell ou scrapy crawl amazon_spider -a target=dell"
            )

        self.asin_list = self._load_asin_list(self.target)
 

    def _load_asin_list(self, target):
        output_dir = Path(get_project_settings().get("JSON_OUTPUT_DIR", "output"))
        target_dir = output_dir / target

        if not target_dir.exists():
            target_dir.mkdir(parents=True, exist_ok=True)
            return []

        asins = []
        for json_file in sorted(target_dir.glob("*.json")):
            with json_file.open(encoding="utf-8") as file:
                batch_data = json.load(file)

            if isinstance(batch_data, dict):
                asins.extend(batch_data.keys())

        unique_asins = []
        seen_asins = set()
        duplicated_asins = set()

        for asin in asins:
            if asin in seen_asins:
                duplicated_asins.add(asin)
                continue

            seen_asins.add(asin)
            unique_asins.append(asin)

        if duplicated_asins:
            logging.getLogger(self.name).warning(
                "ASINs repetidos encontrados em %s: %s",
                target_dir.resolve(),
                sorted(duplicated_asins),
            )

        return unique_asins

    async def start(self):
        user_agent = UserAgent().random
        custom_headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Connection": "keep-alive",
            "User-Agent": user_agent,
        }

        url_search_target = f"https://www.amazon.com/s?k={self.target}"

        yield scrapy.Request(
            url=url_search_target,
            headers=custom_headers,
            callback=self.parse,
            meta={"custom_headers": custom_headers, "target": self.target},
        )

    def parse(self, response):
        if response.status == 503:
            self.logger.warning(
                "Amazon bloqueou o acesso (503). "
                "Inspecione response.text no debugger para ver a página de bloqueio."
            )
            return

        parser = AmazonParser(response, self.asin_list)
        items_raw = parser.parse_page()
        pagination = parser.if_pagination()

        for item_raw in items_raw:
            asin = item_raw["data-csa-c-asin"]
            if asin not in self.asin_list:
                self.asin_list.append(asin)
                yield scrapy.Request(
                    url=f"https://www.amazon.com/dp/{asin}",
                    headers=response.meta["custom_headers"],
                    callback=self.parse_product,
                    meta={
                        "custom_headers": response.meta["custom_headers"],
                        "target": response.meta["target"],
                        "referer": response.url,
                    },
                    cb_kwargs={"item_raw": item_raw},
                    dont_filter=False,
                )

        if pagination:
            last_digit = response.url.split("=")[-1]
            if last_digit.isdigit():
                next_page = int(last_digit) + 1
                url_search_target = f"{response.url}&page={next_page}"
            elif last_digit == response.meta["target"]:
                url_search_target = f"{response.url}&page=2"
            else:
                return

            yield scrapy.Request(
                url=url_search_target,
                headers=response.meta["custom_headers"],
                callback=self.parse,
                meta={
                    "target": response.meta["target"],
                    "custom_headers": response.meta["custom_headers"],
                },
            )

    def _is_blocked_product_response(self, response, parser):
        if response.status in {503, 429}:
            return True

        if len(response.body) < 50_000 and not parser.has_product_content():
            return True

        return False

    def parse_product(self, response, item_raw):
        parser = AmazonParser(response, self.asin_list)

        if self._is_blocked_product_response(response, parser):
            retry_count = response.meta.get("product_retry", 0)
            if retry_count < 2:
                retry_headers = dict(response.meta["custom_headers"])
                retry_headers["User-Agent"] = UserAgent().random

                self.logger.warning(
                    "Resposta incompleta para %s (tentativa %s). Repetindo...",
                    response.url,
                    retry_count + 1,
                )

                yield scrapy.Request(
                    url=response.url,
                    headers=retry_headers,
                    callback=self.parse_product,
                    meta={
                        **response.meta,
                        "custom_headers": retry_headers,
                        "product_retry": retry_count + 1,
                        "referer": response.meta.get(
                            "referer",
                            f"https://www.amazon.com/s?k={self.target}",
                        ),
                    },
                    cb_kwargs={"item_raw": item_raw},
                    dont_filter=True,
                )
                return

            self.logger.error(
                "Não foi possível extrair dados do produto %s após retries.",
                response.url,
            )

        item_parsed = parser.parse_item(item_raw)
        yield item_parsed
