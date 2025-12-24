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
    
    def __init__(self, output_dir="kakaku_data_multi", download_images=True):
        self.output_dir = Path(output_dir)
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
    
    def download_image(self, image_url, model_number, variant_index=0, image_type='main'):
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
            
            # variant_indexを含むファイル名
            filename = f"M{model_number:010d}_v{variant_index}_{image_type}{ext}"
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
    
    def _download_product_images(self, soup, model_number, variant_index=0):
        """製品画像をダウンロード"""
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
                path = self.download_image(img_url, model_number, variant_index, 'main')
                if path:
                    image_paths['main'] = path
        
        # サムネイル画像
        thumb_list = soup.find('ul', class_='p-main_thumb-list')
        if thumb_list:
            thumbnails = thumb_list.find_all('img')
            for i, thumb in enumerate(thumbnails[:5]):
                img_url = thumb.get('src') or thumb.get('data-src')
                if img_url and 'nowprinting' not in img_url:
                    path = self.download_image(img_url, model_number, variant_index, f'thumb_{i+1}')
                    if path:
                        image_paths[f'thumbnail_{i+1}'] = path
        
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
                    current_category = key
                    if value:
                        detailed_specs[f"{key}.{key}"] = value
                    continue
                
                # 実データ行
                if 'p-hikakuTbl-name' in th_class:
                    if current_category:
                        full_key = f"{current_category}.{key}"
                    else:
                        full_key = key
                    detailed_specs[full_key] = value
                else:
                    detailed_specs[key] = value
        
        return detailed_specs
    
    def _extract_specs(self, soup, model_number, url):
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
                'model_number': f"M{model_number:010d}",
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
            detailed_specs = self._extract_variant_specs(hikaku_table, variant_index)
            
            variant_data = {
                'model_number': f"M{model_number:010d}",
                'variant_index': variant_index,
                'variant_name': variant_name,
                'url': url,
                'status': 'success',
                'scraped_at': datetime.now().isoformat(),
                'product_name': base_product_name,
                'maker': maker,
                'series': series,
                'carrier': self._extract_carrier(variant_name),
                'basic_specs': basic_specs,
                'detailed_specs': detailed_specs,
            }
            
            # 全スペックを統合
            all_specs = {**basic_specs, **detailed_specs}
            variant_data['all_specs'] = all_specs
            variant_data['total_specs'] = len(all_specs)
            
            # 主要スペックを抽出
            release_date_raw = all_specs.get('基本仕様.基本仕様', all_specs.get('発売日', ''))
            variant_data['release_date_raw'] = release_date_raw
            variant_data['release_date'] = self.parse_release_date(release_date_raw)
            variant_data['os'] = all_specs.get('基本仕様.OS種類', all_specs.get('OS種類', ''))
            variant_data['cpu'] = all_specs.get('基本仕様.CPU', all_specs.get('CPU', ''))
            variant_data['battery'] = all_specs.get('基本仕様.バッテリー容量', all_specs.get('バッテリー容量', ''))
            variant_data['display_size'] = all_specs.get('画面性能.画面性能', all_specs.get('画面サイズ', ''))
            variant_data['camera_rear'] = all_specs.get('カメラ.カメラ', all_specs.get('カメラ', ''))
            variant_data['weight'] = all_specs.get('サイズ・質量.重量', all_specs.get('重量', ''))
            
            all_variants.append(variant_data)
        
        return all_variants
    
    def _create_single_variant(self, variants):
        """単一型番データの整形"""
        return variants
    
    def scrape_spec(self, model_number, retry=3):
        """スペックページをスクレイピング（複数型番対応）"""
        url = f"https://kakaku.com/keitai/smartphone/model/M{model_number:010d}/spec/"
        
        for attempt in range(retry):
            try:
                response = requests.get(url, headers=self.headers, timeout=30)
                response.encoding = 'shift_jis'
                
                if response.status_code == 404:
                    return [{
                        'model_number': f"M{model_number:010d}",
                        'variant_index': 0,
                        'url': url,
                        'status': 'not_found'
                    }]
                
                response.raise_for_status()
                soup = BeautifulSoup(response.text, 'html.parser')
                variants_data = self._extract_specs(soup, model_number, url)
                
                # 画像をダウンロード（各型番ごと）
                if self.download_images:
                    for variant in variants_data:
                        if variant.get('status') == 'success':
                            image_paths = self._download_product_images(
                                soup, model_number, variant['variant_index']
                            )
                            variant['image_paths'] = image_paths
                
                # ログ出力
                if len(variants_data) == 1:
                    v = variants_data[0]
                    print(f"✓ M{model_number:010d}: {v.get('product_name', 'N/A')} - {v.get('total_specs', 0)} specs")
                else:
                    print(f"✓ M{model_number:010d}: {variants_data[0].get('product_name', 'N/A')} - {len(variants_data)} variants")
                    for v in variants_data:
                        print(f"    [{v['variant_index']}] {v.get('variant_name', 'N/A')}")
                
                return variants_data
                
            except requests.exceptions.Timeout:
                print(f"⚠ M{model_number:010d}: Timeout (attempt {attempt + 1}/{retry})")
                if attempt < retry - 1:
                    time.sleep(2)
                    continue
                return [{
                    'model_number': f"M{model_number:010d}",
                    'variant_index': 0,
                    'url': url,
                    'status': 'timeout'
                }]
            except Exception as e:
                print(f"✗ M{model_number:010d}: {str(e)}")
                return [{
                    'model_number': f"M{model_number:010d}",
                    'variant_index': 0,
                    'url': url,
                    'status': 'error',
                    'error': str(e)
                }]
    
    def scrape_range(self, start, end, delay=2.0):
        """指定範囲をスクレイピング"""
        print(f"スクレイピング開始: M{start:010d} ~ M{end:010d}")
        print(f"リクエスト間隔: {delay}秒")
        print(f"画像ダウンロード: {'有効' if self.download_images else '無効'}")
        print(f"複数型番対応: 有効")
        print("-" * 70)
        
        for model_num in range(start, end + 1):
            variants = self.scrape_spec(model_num)
            # すべての型番をフラットに追加
            self.results.extend(variants)
            
            if model_num < end:
                time.sleep(delay)
        
        return self.results
    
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
            'model_number', 'variant_index', 'variant_name', 'carrier',
            'product_name', 'maker', 'series',
            'release_date', 'release_date_raw', 'os', 'cpu', 'battery',
            'display_size', 'camera_rear', 'weight', 'main_image',
            'total_specs', 'url', 'status', 'scraped_at'
        ]
        
        with open(output_path, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            
            for result in self.results:
                row = result.copy()
                # 画像パスを追加
                if result.get('image_paths'):
                    row['main_image'] = result['image_paths'].get('main', '')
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
        
        # ユニークなmodel_number数
        unique_models = len(set(r['model_number'] for r in self.results))
        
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
    
    # サンプル実行
    scraper.scrape_range(1, 1177, delay=2.0)
    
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
    print("全1177件を取得する場合:")
    print("=" * 70)
    print("scraper.scrape_range(1, 1177, delay=2.0)")
    print()
    print("※ 所要時間目安: 約40-60分")
    print("※ 複数型番がある場合、すべての型番が個別レコードとして保存されます")


if __name__ == "__main__":
    main()
