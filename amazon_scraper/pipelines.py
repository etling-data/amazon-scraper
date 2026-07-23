import json
from datetime import datetime
from pathlib import Path

from itemadapter import ItemAdapter
from scrapy import signals


class AmazonJsonBatchPipeline:
    def __init__(self, output_dir, batch_size):
        self.output_dir = Path(output_dir)
        self.batch_size = batch_size
        self.target = None
        self.target_dir = None
        self.buffer = []

    @classmethod
    def from_crawler(cls, crawler):
        pipeline = cls(
            output_dir=crawler.settings.get("JSON_OUTPUT_DIR", "output"),
            batch_size=crawler.settings.getint("JSON_BATCH_SIZE", 100),
        )
        crawler.signals.connect(pipeline.spider_opened, signals.spider_opened)
        crawler.signals.connect(pipeline.spider_closed, signals.spider_closed)
        return pipeline

    def spider_opened(self, spider):
        self.target = spider.target
        self.target_dir = self.output_dir / self.target
        self.target_dir.mkdir(parents=True, exist_ok=True)
        spider.logger.info("Salvando JSON em: %s", self.target_dir.resolve())

    def process_item(self, item, spider):
        self.buffer.append(dict(ItemAdapter(item)))

        while len(self.buffer) >= self.batch_size:
            batch_records = self.buffer[: self.batch_size]
            self.buffer = self.buffer[self.batch_size :]
            self._flush_batch(spider, batch_records)

        return item

    def spider_closed(self, spider):
        if self.buffer:
            self._flush_batch(spider, self.buffer)
            self.buffer.clear()

    def _flush_batch(self, spider, batch_records):
        batch_data = {}
        for record in batch_records:
            batch_data.update(record)

        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
        file_path = self.target_dir / f"{self.target}-{timestamp}.json"

        with file_path.open("w", encoding="utf-8") as file:
            json.dump(batch_data, file, ensure_ascii=False, indent=2)

        keys = list(batch_data.keys())
        spider.logger.info(
            "Batch salvo: %s | chaves (%s): %s",
            file_path.name,
            len(keys),
            keys,
        )
