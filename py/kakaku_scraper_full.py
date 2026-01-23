import requests
from bs4 import BeautifulSoup
import json
import csv
import time
from pathlib import Path
from datetime import datetime
import urllib.parse
import re

class KakakuMultiVariantScraper:
    """価格.comスマートフォンスクレイパー（複数型番対応版）"""
    
    # 季節から月への変換マッピング
    SEASON_TO_DATE = {
        '春': '03-01',
        '夏': '06-01', 
        '秋': '09-01',
        '冬': '12-01',
    }
    
    def __init__(self, output_dir=None, download_images=True):
        base_dir = Path(__file__).resolve().parent.parent
        default_output = base_dir / "data" / "kakaku_multi"
        self.output_dir = Path(output_dir) if output_dir else default_output
        self.output_dir.mkdir(exist_ok=True, parents=True)
        
        self.image_dir = self.output_dir / "images"
        self.image_dir.mkdir(exist_ok=True)
        
        self.download_images = download_images
        self.results = []  # すべての型番データを格納（フラット構造）
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'ja,en-US;q=0.9,en;q=0.8',
        }
    
    def _extract_processed_models(self, records):
        """既存データから取得済みのkakakucom_id（数値）集合を作成"""
        processed = set()
        for record in records:
            # 旧データ互換: model_number も確認
            model_str = record.get('kakakucom_id') or record.get('model_number') or ''
            if isinstance(model_str, int):
                processed.add(model_str)
                continue
            if isinstance(model_str, str):
                match = re.search(r'(\d+)', model_str)
                if match:
                    processed.add(int(match.group(1)))
        return processed
    
    def load_existing_results(self, checkpoint_filename="kakaku_multi_variant_checkpoint.json", final_filename="kakaku_multi_variant.json"):
        """再開用に既存結果を読み込み"""
        checkpoint_path = self.output_dir / checkpoint_filename
        final_path = self.output_dir / final_filename
        
        checkpoint_data = None
        final_data = None
        source_label = None

        if checkpoint_path.exists():
            with open(checkpoint_path, 'r', encoding='utf-8') as f:
                checkpoint_data = json.load(f)
        if final_path.exists():
            with open(final_path, 'r', encoding='utf-8') as f:
                final_data = json.load(f)

        if checkpoint_data is None and final_data is None:
            return set()

        processed_models = set()
        if checkpoint_data:
            processed_models |= self._extract_processed_models(checkpoint_data)
        if final_data:
            processed_models |= self._extract_processed_models(final_data)

        if checkpoint_data is not None and final_data is not None:
            if len(final_data) >= len(checkpoint_data):
                self.results = final_data
                source_label = f"{final_path.name} (+{checkpoint_path.name})"
            else:
                self.results = checkpoint_data
                source_label = f"{checkpoint_path.name} (+{final_path.name})"
        elif checkpoint_data is not None:
            self.results = checkpoint_data
            source_label = checkpoint_path.name
        else:
            self.results = final_data
            source_label = final_path.name

        print(f"再開モード: {len(processed_models)}モデル分の既存データを読み込み ({source_label})")
        return processed_models
    
    def _save_checkpoint(self, filename="kakaku_multi_variant_checkpoint.json"):
        """途中経過を保存"""
        path = self.output_dir / filename
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, ensure_ascii=False, indent=2)
        print(f"  💾 チェックポイント保存: {path.name} ({len(self.results)}レコード)")
        return path
    
    def parse_release_date(self, date_str):
        """発売日文字列を日付形式（YYYY-MM-DD）に変換"""
        if not date_str or date_str.strip() == '':
            return '不明'
        
        date_str = date_str.strip()
        
        # YYYY年MM月DD日
        match = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', date_str)
        if match:
            year, month, day = match.groups()
            return f"{year}-{int(month):02d}-{int(day):02d}"
        
        # YYYY年MM月
        match = re.search(r'(\d{4})年(\d{1,2})月', date_str)
        if match:
            year, month = match.groups()
            return f"{year}-{int(month):02d}-01"
        
        # 季節表現
        for season, month_day in self.SEASON_TO_DATE.items():
            if season in date_str:
                match = re.search(r'(\d{4})年', date_str)
                if match:
                    year = match.group(1)
                    return f"{year}-{month_day}"
        
        # YYYY年のみ
        match = re.search(r'(\d{4})年', date_str)
        if match:
            year = match.group(1)
            return f"{year}-01-01"
        
        # 未定系
        if any(word in date_str for word in ['未定', '未発売', '時期未定', '近日', '近々', '準備中']):
            return '不明'
        
        return '不明'
    
    def download_image(self, image_url, kakakucom_id, image_type='main'):
        """画像をダウンロード"""
        if not image_url or not self.download_images:
            return None
        
        try:
            if image_url.startswith('//'):
                image_url = 'https:' + image_url
            elif image_url.startswith('/'):
                image_url = 'https://kakaku.com' + image_url
            
            ext = Path(urllib.parse.urlparse(image_url).path).suffix
            if not ext:
                ext = '.jpg'
            
            filename = f"M{kakakucom_id:010d}_{image_type}{ext}"
            filepath = self.image_dir / filename
            
            if filepath.exists():
                return str(filepath.relative_to(self.output_dir))
            
            response = requests.get(image_url, headers=self.headers, timeout=10)
            response.raise_for_status()
            
            with open(filepath, 'wb') as f:
                f.write(response.content)
            
            print(f"  📷 画像保存: {filename}")
            return str(filepath.relative_to(self.output_dir))
            
        except Exception as e:
            print(f"  ⚠ 画像ダウンロード失敗: {str(e)}")
            return None
    
    def _download_product_images(self, soup, kakakucom_id):
        """製品画像をダウンロード（メイン1枚のみ）"""
        image_paths = {}
        
        # メイン画像
        main_img = soup.find('img', class_='p-main_thumb-main-img')
        if not main_img:
            main_img = soup.find('img', {'id': 'js-prdimg'})
        if not main_img:
            main_img = soup.find('img', class_='p-main_photo')
        
        if main_img:
            img_url = main_img.get('src') or main_img.get('data-src')
            if img_url:
                path = self.download_image(img_url, kakakucom_id, 'main')
                if path:
                    image_paths['main'] = path
        
        return image_paths
    
    def _extract_carrier(self, variant_name):
        """型番名からキャリア情報を抽出"""
        if 'docomo' in variant_name or 'ドコモ' in variant_name:
            return 'docomo'
        elif 'au' in variant_name:
            return 'au'
        elif 'SoftBank' in variant_name or 'ソフトバンク' in variant_name:
            return 'SoftBank'
        elif 'Y!mobile' in variant_name or 'ワイモバイル' in variant_name:
            return 'Y!mobile'
        elif '楽天' in variant_name or 'Rakuten' in variant_name:
            return '楽天モバイル'
        elif 'SIMフリー' in variant_name or 'SIM free' in variant_name:
            return 'SIMフリー'
        return ''
    
    def _extract_variant_specs(self, hikaku_table, variant_index):
        """指定variantのスペックを抽出"""
        detailed_specs = {}
        rows = hikaku_table.find_all('tr')[1:]  # ヘッダーをスキップ
        current_category = None
        
        for row in rows:
            th = row.find('th')
            tds = row.find_all('td')
            
            if th and len(tds) > variant_index:
                th_class = th.get('class', [])
                key = th.get_text(strip=True)
                value = tds[variant_index].get_text(strip=True)
                
                # カテゴリ見出し行
                if 'p-hikakuTbl-specttl' in th_class:
                    current_category = key or None
                    if current_category and current_category not in detailed_specs:
                        detailed_specs[current_category] = {}
                    continue
                
                # 実データ行
                target = detailed_specs
                if current_category:
                    target = detailed_specs.setdefault(current_category, {})
                
                if 'p-hikakuTbl-name' in th_class:
                    if key:
                        target[key] = value
                else:
                    if key:
                        target[key] = value
        
        return detailed_specs

    def _flatten_dict(self, data, parent_key='', sep='.'):
        """ネストしたdictをフラットなdictに変換"""
        items = {}
        for k, v in data.items():
            new_key = f"{parent_key}{sep}{k}" if parent_key else k
            if isinstance(v, dict):
                items.update(self._flatten_dict(v, new_key, sep=sep))
            else:
                items[new_key] = v
        return items
    
    def _extract_specs(self, soup, kakakucom_id, url):
        """スペックデータを抽出（複数型番対応）"""
        
        # 基本情報
        title = soup.find('h2', {'id': 'productName'})
        base_product_name = title.get_text(strip=True) if title else ''
        
        maker_link = soup.find('a', href=lambda x: x and '/keitai/smartphone/?pdf_ma=' in x)
        maker = maker_link.get_text(strip=True) if maker_link else ''
        
        series_link = soup.find('a', href=lambda x: x and '/keitai/smartphone/?pdf_se=' in x)
        series = series_link.get_text(strip=True) if series_link else ''
        
        # 基本スペック (p-main_table)
        basic_specs = {}
        main_table = soup.find('table', class_='p-main_table')
        if main_table:
            rows = main_table.find_all('tr')
            for row in rows:
                th = row.find('th')
                td = row.find('td')
                if th and td:
                    key = th.get_text(strip=True)
                    value = td.get_text(strip=True)
                    basic_specs[key] = value
        
        # 詳細スペック (p-hikakuTbl)
        hikaku_table = soup.find('table', class_='p-hikakuTbl')
        
        if not hikaku_table:
            # テーブルがない場合は単一型番
            return self._create_single_variant([{
                'kakakucom_id': f"M{kakakucom_id:010d}",
                'variant_index': 0,
                'variant_name': '',
                'base_product_name': base_product_name,
                'maker': maker,
                'series': series,
                'basic_specs': basic_specs,
                'detailed_specs': {},
                'url': url
            }])
        
        # ヘッダー行から型番名を取得
        first_row = hikaku_table.find('tr')
        variant_names = []
        if first_row:
            header_cells = first_row.find_all('td')
            for cell in header_cells:
                text = cell.get_text(strip=True)
                if text:
                    variant_names.append(text)
        
        # 型番数を確認
        num_variants = len(variant_names)
        
        if num_variants == 0:
            num_variants = 1
            variant_names = ['']
        
        # 各型番ごとにデータを作成
        all_variants = []
        
        for variant_index in range(num_variants):
            variant_name = variant_names[variant_index] if variant_index < len(variant_names) else ''
            detailed_specs_nested = self._extract_variant_specs(hikaku_table, variant_index)
            detailed_specs_flat = self._flatten_dict(detailed_specs_nested)
            product_name = variant_name or base_product_name
            
            variant_data = {
                'kakakucom_id': f"M{kakakucom_id:010d}",
                'variant_index': variant_index,
                'variant_name': variant_name,
                'url': url,
                'status': 'success',
                'scraped_at': datetime.now().isoformat(),
                'product_name': product_name,
                'maker': maker,
                'series': series,
                'carrier': self._extract_carrier(variant_name),
                'basic_specs': basic_specs,
                'detailed_specs': detailed_specs_nested,
                'detailed_specs_flat': detailed_specs_flat,
            }
            
            # 全スペックを統合
            all_specs = {**basic_specs, **detailed_specs_flat}
            variant_data['all_specs'] = all_specs
            variant_data['total_specs'] = len(all_specs)
            
            # 主要スペックを抽出
            release_date_raw = all_specs.get('基本仕様.発売日', all_specs.get('発売日', ''))
            variant_data['release_date_raw'] = release_date_raw
            variant_data['release_date'] = self.parse_release_date(release_date_raw)
            variant_data['os'] = all_specs.get('基本仕様.OS種類', all_specs.get('OS種類', ''))
            variant_data['cpu'] = all_specs.get('基本仕様.CPU', all_specs.get('CPU', ''))
            variant_data['battery'] = all_specs.get('基本仕様.バッテリー容量', all_specs.get('バッテリー容量', ''))
            variant_data['display_size'] = all_specs.get('画面性能.画面サイズ', all_specs.get('画面サイズ', ''))
            variant_data['camera_rear'] = all_specs.get('カメラ.カメラ', all_specs.get('カメラ', ''))
            variant_data['weight'] = all_specs.get('サイズ・質量.重量', all_specs.get('重量', ''))
            
            all_variants.append(variant_data)
        
        return all_variants
    
    def _create_single_variant(self, variants):
        """単一型番データの整形"""
        return variants
    
    def scrape_spec(self, kakakucom_id, retry=3):
        """スペックページをスクレイピング（複数型番対応）"""
        url = f"https://kakaku.com/keitai/smartphone/model/M{kakakucom_id:010d}/spec/"
        
        for attempt in range(retry):
            try:
                response = requests.get(url, headers=self.headers, timeout=30)
                response.encoding = 'shift_jis'
                
                if self._is_missing_page(response):
                    return [{
                        'kakakucom_id': f"M{kakakucom_id:010d}",
                        'variant_index': 0,
                        'url': url,
                        'status': 'not_found'
                    }]
                
                response.raise_for_status()
                soup = BeautifulSoup(response.text, 'html.parser')
                variants_data = self._extract_specs(soup, kakakucom_id, url)
                
                # 画像をダウンロード（モデルごとに1枚のみ共有）
                if self.download_images:
                    image_paths = self._download_product_images(soup, kakakucom_id)
                    for variant in variants_data:
                        if variant.get('status') == 'success':
                            variant['image_paths'] = image_paths
                
                # ログ出力
                if len(variants_data) == 1:
                    v = variants_data[0]
                    print(f"✓ M{kakakucom_id:010d}: {v.get('product_name', 'N/A')} - {v.get('total_specs', 0)} specs")
                else:
                    print(f"✓ M{kakakucom_id:010d}: {variants_data[0].get('product_name', 'N/A')} - {len(variants_data)} variants")
                    for v in variants_data:
                        print(f"    [{v['variant_index']}] {v.get('variant_name', 'N/A')}")
                
                return variants_data
                
            except requests.exceptions.Timeout:
                print(f"⚠ M{kakakucom_id:010d}: Timeout (attempt {attempt + 1}/{retry})")
                if attempt < retry - 1:
                    time.sleep(2)
                    continue
                return [{
                    'kakakucom_id': f"M{kakakucom_id:010d}",
                    'variant_index': 0,
                    'url': url,
                    'status': 'timeout'
                }]
            except Exception as e:
                print(f"✗ M{kakakucom_id:010d}: {str(e)}")
                return [{
                    'kakakucom_id': f"M{kakakucom_id:010d}",
                    'variant_index': 0,
                    'url': url,
                    'status': 'error',
                    'error': str(e)
                }]
    
    def _is_missing_page(self, response):
        """未作成ページかどうかを判定"""
        if response.status_code == 404:
            return True
        if "/error.html" in response.url:
            return True
        text = response.text or ""
        if not text:
            return False
        soup = BeautifulSoup(text, 'html.parser')
        status = soup.find('span', {'id': 's-statusCode'})
        if status and status.get_text(strip=True) == '404':
            return True
        title = soup.find('title')
        if title and title.get_text(strip=True) == 'お探しのページが見つかりません - 価格.com':
            return True
        h1 = soup.find('h1')
        if h1 and h1.get_text(strip=True) == 'お探しのページが見つかりません':
            return True
        return False

    def scrape_range(self, start, end, delay=2.0, resume=False, checkpoint_every=10, checkpoint_filename="kakaku_multi_variant_checkpoint.json"):
        """指定範囲をスクレイピング（再開対応）"""
        processed_models = set()
        if resume:
            processed_models = self.load_existing_results(checkpoint_filename=checkpoint_filename)
        
        print(f"スクレイピング開始: M{start:010d} ~ M{end:010d}")
        print(f"リクエスト間隔: {delay}秒")
        print(f"画像ダウンロード: {'有効' if self.download_images else '無効'}")
        print(f"複数型番対応: 有効")
        if resume:
            print(f"再開: {len(processed_models)}モデルをスキップして続行")
        print("-" * 70)
        
        processed_since_checkpoint = 0
        
        for model_num in range(start, end + 1):
            if resume and model_num in processed_models:
                print(f"↩ スキップ: M{model_num:010d} (既存データ)")
                continue
            
            variants = self.scrape_spec(model_num)
            # すべての型番をフラットに追加
            self.results.extend(variants)
            
            if resume:
                processed_since_checkpoint += 1
                if processed_since_checkpoint >= checkpoint_every or model_num == end:
                    self._save_checkpoint(checkpoint_filename)
                    processed_since_checkpoint = 0
            
            if model_num < end:
                time.sleep(delay)
        
        return self.results

    def scrape_until_missing(self, start, delay=2.0, resume=False, checkpoint_every=10, checkpoint_filename="kakaku_multi_variant_checkpoint.json", stop_after=1, max_id=None):
        """未作成ページが続くまでスクレイピング（自動検知）"""
        processed_models = set()
        if resume:
            processed_models = self.load_existing_results(checkpoint_filename=checkpoint_filename)

        print(f"スクレイピング開始: M{start:010d} ~ (未作成ページ検知で停止)")
        print(f"リクエスト間隔: {delay}秒")
        print(f"画像ダウンロード: {'有効' if self.download_images else '無効'}")
        print(f"複数型番対応: 有効")
        if resume:
            print(f"再開: {len(processed_models)}モデルをスキップして続行")
        print(f"停止条件: 未作成ページ {stop_after} 件連続")
        print("-" * 70)

        processed_since_checkpoint = 0
        consecutive_missing = 0
        model_num = start

        while True:
            if max_id is not None and model_num > max_id:
                break

            if resume and model_num in processed_models:
                print(f"↩ スキップ: M{model_num:010d} (既存データ)")
                model_num += 1
                continue

            variants = self.scrape_spec(model_num)
            self.results.extend(variants)

            status = variants[0].get('status') if variants else 'error'
            if status == 'not_found':
                consecutive_missing += 1
                if consecutive_missing >= stop_after:
                    print(f"⛔ 未作成ページを検知: M{model_num:010d} (連続{consecutive_missing}件)")
                    break
            else:
                consecutive_missing = 0

            if resume:
                processed_since_checkpoint += 1
                if processed_since_checkpoint >= checkpoint_every:
                    self._save_checkpoint(checkpoint_filename)
                    processed_since_checkpoint = 0

            model_num += 1
            time.sleep(delay)

        if resume:
            self._save_checkpoint(checkpoint_filename)

        return self.results

    def scrape_new(self, delay=2.0, checkpoint_every=10, checkpoint_filename="kakaku_multi_variant_checkpoint.json", stop_after=1):
        """既存データの続きから新規分だけ取得"""
        processed_models = self.load_existing_results(checkpoint_filename=checkpoint_filename)
        start = max(processed_models) + 1 if processed_models else 1
        print(f"既存データの続きから取得: M{start:010d} ~")
        return self.scrape_until_missing(
            start=start,
            delay=delay,
            resume=False,
            checkpoint_every=checkpoint_every,
            checkpoint_filename=checkpoint_filename,
            stop_after=stop_after,
        )
    
    def save_json(self, filename="kakaku_multi_variant.json"):
        """JSON形式で保存"""
        output_path = self.output_dir / filename
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, ensure_ascii=False, indent=2)
        print(f"\n✓ JSON保存完了: {output_path}")
        print(f"  総レコード数: {len(self.results)}")
        return output_path
    
    def save_csv(self, filename="kakaku_multi_variant.csv"):
        """CSV形式で保存"""
        if not self.results:
            return
        
        output_path = self.output_dir / filename
        
        fieldnames = [
            'kakakucom_id',
            'variant_name',
            'url',
            'scraped_at',
            'product_name',
            'maker',
            'series',
            'carrier',
            'basic_specs',  # JSON文字列
            '発売日',
            '画面サイズ',
            '重量',
            'OS種類?',
            '内蔵メモリ(ROM)?',
            '充電器・充電ケーブル',
            '外部メモリタイプ',
            '画面解像度',
            'release_date',
            'os',
            'camera_rear',
            'main_image',
            'total_specs',
            'status'
        ]
        
        with open(output_path, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            
            for result in self.results:
                all_specs = result.get('all_specs', {})
                basic_specs = result.get('basic_specs', {})
                
                row = {
                    'kakakucom_id': result.get('kakakucom_id'),
                    'variant_name': result.get('variant_name'),
                    'url': result.get('url'),
                    'scraped_at': result.get('scraped_at'),
                    'product_name': result.get('product_name'),
                    'maker': result.get('maker'),
                    'series': result.get('series'),
                    'carrier': result.get('carrier'),
                    'basic_specs': json.dumps(basic_specs, ensure_ascii=False),
                    '発売日': basic_specs.get('発売日') or all_specs.get('基本仕様.発売日') or all_specs.get('発売日', ''),
                    '画面サイズ': basic_specs.get('画面サイズ') or all_specs.get('画面性能.画面サイズ') or all_specs.get('画面サイズ', ''),
                    '重量': basic_specs.get('重量') or all_specs.get('サイズ・質量.重量') or all_specs.get('重量', ''),
                    'OS種類?': basic_specs.get('OS種類') or all_specs.get('基本仕様.OS種類') or all_specs.get('OS種類', ''),
                    '内蔵メモリ(ROM)?': basic_specs.get('内蔵メモリ(ROM)') or all_specs.get('基本仕様.内蔵メモリ(ROM)') or all_specs.get('内蔵メモリ(ROM)', ''),
                    '充電器・充電ケーブル': basic_specs.get('充電器・充電ケーブル') or all_specs.get('基本仕様.充電器・充電ケーブル') or all_specs.get('充電器・充電ケーブル', ''),
                    '外部メモリタイプ': basic_specs.get('外部メモリタイプ') or all_specs.get('基本仕様.外部メモリタイプ') or all_specs.get('外部メモリタイプ', ''),
                    '画面解像度': basic_specs.get('画面解像度') or all_specs.get('画面性能.画面解像度') or all_specs.get('画面解像度', ''),
                    'release_date': result.get('release_date'),
                    'os': result.get('os'),
                    'camera_rear': result.get('camera_rear'),
                    'main_image': (result.get('image_paths') or {}).get('main', ''),
                    'total_specs': result.get('total_specs'),
                    'status': result.get('status'),
                }
                
                writer.writerow(row)
        
        print(f"✓ CSV保存完了: {output_path}")
        print(f"  総レコード数: {len(self.results)}")
        return output_path
    
    def get_statistics(self):
        """統計情報"""
        total = len(self.results)
        success = sum(1 for r in self.results if r.get('status') == 'success')
        not_found = sum(1 for r in self.results if r.get('status') == 'not_found')
        error = sum(1 for r in self.results if r.get('status') in ['error', 'timeout'])
        
        # ユニークなkakakucom_id数
        unique_models = len(set(r['kakakucom_id'] for r in self.results))
        
        # 画像ダウンロード統計
        images_downloaded = sum(
            len(r.get('image_paths', {})) 
            for r in self.results 
            if r.get('status') == 'success'
        )
        
        return {
            'total_variants': total,
            'unique_models': unique_models,
            'success': success,
            'not_found': not_found,
            'error': error,
            'success_rate': f"{success/total*100:.1f}%" if total > 0 else "0%",
            'images_downloaded': images_downloaded
        }


def main():
    """メイン実行"""
    scraper = KakakuMultiVariantScraper(download_images=True)
    
    print("=" * 70)
    print("価格.com スマートフォンスクレイパー（複数型番対応版）")
    print("=" * 70)
    print()
    
    # 自動検知で新規分のみ取得
    scraper.scrape_new(delay=2.0, checkpoint_every=5, stop_after=2)
    
    # 保存
    scraper.save_json()
    scraper.save_csv()
    
    # 統計
    print("\n" + "=" * 70)
    print("結果:")
    print("=" * 70)
    stats = scraper.get_statistics()
    for key, value in stats.items():
        print(f"{key}: {value}")
    
    print("\n" + "=" * 70)
    print("自動検知で追加分を取得する場合:")
    print("=" * 70)
    print("scraper.scrape_new(delay=2.0, checkpoint_every=5, stop_after=2)")
    print()
    print("※ 所要時間目安: 約40-60分")
    print("※ 複数型番がある場合、すべての型番が個別レコードとして保存されます")


if __name__ == "__main__":
    main()
