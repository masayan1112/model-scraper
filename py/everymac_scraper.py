#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EveryMac.com / EveryiPhone.com / EveryiPad.com スクレイパー
Apple Devices CSVからURLを読み込んでスペックと画像を取得
"""

# ============================================================
# 🔧 実行設定（ここを編集してください）
# ============================================================

# 入力ファイル
INPUT_CSV = "apple_devices.csv"  # URLが含まれるCSVファイル

# スクレイピング範囲
START_INDEX = 0          # 開始行番号（0以上）
END_INDEX = 339         # 終了行番号（テストは10、全件は339）

# オプション設定
DOWNLOAD_IMAGES = True   # 画像ダウンロード（True=有効, False=無効）
REQUEST_DELAY = 2.0      # リクエスト間隔（秒）推奨: 2.0以上

# レジューム機能
RESUME_MODE = False      # True=既存データから続き, False=最初から
RESUME_FILE = "everymac_backup.json"

# ============================================================

import requests
from bs4 import BeautifulSoup
import json
import csv
import time
from pathlib import Path
from datetime import datetime
import urllib.parse
import re
import pandas as pd

class EveryMacScraper:
    """EveryMac.com スクレイパー"""
    
    def __init__(self, output_dir=None, download_images=True, resume_file=None):
        base_dir = Path(__file__).resolve().parent.parent
        default_output = base_dir / "data" / "everymac"
        self.output_dir = Path(output_dir) if output_dir else default_output
        self.output_dir.mkdir(exist_ok=True, parents=True)
        
        self.image_dir = self.output_dir / "images"
        self.image_dir.mkdir(exist_ok=True)
        
        self.download_images = download_images
        self.results = []
        self.completed_urls = set()
        self.resume_file = resume_file
        
        if resume_file:
            self._load_existing_data(resume_file)
        
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9,ja;q=0.8',
        }
    
    def _load_existing_data(self, resume_file):
        """既存データを読み込み"""
        resume_path = self.output_dir / resume_file
        if resume_path.exists():
            try:
                with open(resume_path, 'r', encoding='utf-8') as f:
                    self.results = json.load(f)
                
                for item in self.results:
                    if item.get('status') == 'success':
                        self.completed_urls.add(item['url'])
                
                print(f"📂 既存データを読み込みました: {len(self.results)}レコード")
                print(f"   取得済みURL数: {len(self.completed_urls)}")
                print()
            except Exception as e:
                print(f"⚠ 既存データの読み込みに失敗: {e}")
                self.results = []
                self.completed_urls = set()
    
    def download_image(self, image_url, index, image_type='main'):
        """画像をダウンロード"""
        if not image_url or not self.download_images:
            return None
        
        try:
            # 相対URLを絶対URLに変換
            if image_url.startswith('/'):
                image_url = 'https://everymac.com' + image_url
            
            ext = Path(urllib.parse.urlparse(image_url).path).suffix
            if not ext:
                ext = '.jpg'
            
            filename = f"apple_{index:04d}_{image_type}{ext}"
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
    
    def _extract_model_id(self, url):
        """URLからModel_IDを抽出"""
        # 例: https://everymac.com//systems/apple/iphone/specs/apple-iphone-3g-specs.html
        # → apple-iphone-3g-specs
        import re
        match = re.search(r'/specs/(.+?)\.html', url)
        if match:
            return match.group(1)
        return ''
    
    def scrape_page(self, url, index, retry=3):
        """1ページをスクレイピング"""
        for attempt in range(retry):
            try:
                response = requests.get(url, headers=self.headers, timeout=30)
                response.raise_for_status()
                
                soup = BeautifulSoup(response.text, 'html.parser')
                data = self._extract_data(soup, url, index)
                
                model_id = data.get('model_id', 'N/A')
                model_name = data.get('model_name', 'N/A')[:40]
                print(f"✓ [{index:3d}] {model_id:15s} {model_name} - {len(data.get('specs', {}))} specs")
                return data
                
            except requests.exceptions.Timeout:
                print(f"⚠ [{index:3d}] Timeout (attempt {attempt + 1}/{retry})")
                if attempt < retry - 1:
                    time.sleep(2)
                    continue
                return {
                    'index': index,
                    'url': url,
                    'status': 'timeout'
                }
            except Exception as e:
                print(f"✗ [{index:3d}] Error: {str(e)}")
                return {
                    'index': index,
                    'url': url,
                    'status': 'error',
                    'error': str(e)
                }
    
    def _extract_data(self, soup, url, index):
        """ページからデータを抽出"""
        data = {
            'index': index,
            'url': url,
            'status': 'success',
            'scraped_at': datetime.now().isoformat()
        }
        
        # ページタイトルからモデル名とModel_IDを取得
        title = soup.find('title')
        if title:
            title_text = title.get_text()
            
            # Model_ID（iPhone10,1 形式）を抽出
            model_id_match = re.search(r'(iPhone\d+,\d+|iPad\d+,\d+|iPod\d+,\d+)', title_text)
            if model_id_match:
                data['model_id'] = model_id_match.group(1)
            else:
                data['model_id'] = ''
            
            # モデル名を抽出
            match = re.match(r'^(.+?)\s+Specs', title_text)
            if match:
                data['model_name'] = match.group(1).strip()
            else:
                data['model_name'] = title_text.split(':')[0].strip()
        
        # デバイスタイプを判定
        if 'iphone' in url.lower():
            data['device_type'] = 'iPhone'
        elif 'ipad' in url.lower():
            data['device_type'] = 'iPad'
        elif 'ipod' in url.lower():
            data['device_type'] = 'iPod'
        else:
            data['device_type'] = 'Unknown'
        
        # すべてのテーブルからスペックを抽出
        specs = {}
        tables = soup.find_all('table')
        
        for table in tables:
            rows = table.find_all('tr')
            for row in rows:
                cells = row.find_all(['th', 'td'])
                if len(cells) >= 2:
                    key = cells[0].get_text(strip=True).replace(':', '')
                    value = cells[1].get_text(strip=True)
                    
                    # 有効なスペック項目のみ保存
                    if key and value and len(key) < 100 and key != 'Details':
                        # 既存のキーがあれば上書きしない（最初の値を優先）
                        if key not in specs:
                            specs[key] = value
        
        data['specs'] = specs
        data['total_specs'] = len(specs)
        
        # 主要スペックを個別フィールドとして抽出
        data['introduction_date'] = specs.get('Introduction Date', '')
        data['discontinued_date'] = specs.get('Discontinued Date', '')
        data['processor_speed'] = specs.get('Processor Speed', '')
        data['ram'] = specs.get('Onboard RAM', '')
        data['storage'] = specs.get('Storage', specs.get('Storage Options', ''))
        data['display'] = specs.get('Built-in Display', '')
        data['battery_life'] = specs.get('Battery Life (Voice)', specs.get('Battery Life', ''))
        data['dimensions'] = specs.get('Dimensions', '')
        data['weight'] = specs.get('Weight', '')
        data['model_number'] = specs.get('Apple Model No', specs.get('Model Number', ''))
        data['order_number'] = specs.get('Apple Order No', '')
        data['os'] = specs.get('Pre-Installed OS', '')
        
        # 画像をダウンロード
        if self.download_images:
            image_paths = self._download_images(soup, index)
            data['image_paths'] = image_paths
        
        return data
    
    def _download_images(self, soup, index):
        """製品画像をダウンロード"""
        image_paths = {}
        
        # 製品画像を探す（iPhone/iPad/iPodの画像）
        product_images = soup.find_all('img', alt=lambda x: x and any(
            device in x for device in ['iPhone', 'iPad', 'iPod', 'Apple']
        ))
        
        for i, img in enumerate(product_images[:5]):
            img_url = img.get('src')
            if img_url and 'pictures' in img_url:  # 製品画像のみ
                img_type = 'main' if i == 0 else f'image_{i+1}'
                path = self.download_image(img_url, index, img_type)
                if path:
                    image_paths[img_type] = path
        
        return image_paths
    
    def scrape_from_csv(self, csv_path, start_index=0, end_index=None, delay=2.0):
        """CSVファイルからURLを読み込んでスクレイピング"""
        
        # CSVを読み込み
        df = pd.read_csv(csv_path)
        
        if 'URL' not in df.columns:
            raise ValueError("CSV に 'URL' カラムが見つかりません")
        
        urls = df['URL'].tolist()
        total = len(urls)
        
        if end_index is None or end_index >= total:
            end_index = total - 1
        
        print(f"📂 CSV読み込み: {total}件のURL")
        print(f"🎯 スクレイピング範囲: {start_index} ~ {end_index} ({end_index - start_index + 1}件)")
        print(f"⏱️  リクエスト間隔: {delay}秒")
        print(f"📷 画像ダウンロード: {'有効' if self.download_images else '無効'}")
        if self.completed_urls:
            print(f"♻️  レジューム: {len(self.completed_urls)}件をスキップ")
        print("-" * 70)
        
        skipped_count = 0
        new_count = 0
        
        for i in range(start_index, end_index + 1):
            url = urls[i]
            
            # スキップチェック
            if url in self.completed_urls:
                skipped_count += 1
                if skipped_count <= 3:
                    print(f"⏭ [{i:3d}] スキップ（取得済み）")
                elif skipped_count == 4:
                    print(f"⏭ ... （スキップ継続中）")
                continue
            
            # スクレイピング実行
            result = self.scrape_page(url, i)
            self.results.append(result)
            new_count += 1
            
            if result.get('status') == 'success':
                self.completed_urls.add(url)
            
            # 自動保存（10件ごと）
            if new_count % 10 == 0:
                self._auto_save()
            
            if i < end_index:
                time.sleep(delay)
        
        print(f"\n📊 スキップ: {skipped_count}件, 新規取得: {new_count}件")
        return self.results
    
    def _auto_save(self):
        """自動保存"""
        if self.resume_file:
            backup_file = self.output_dir / self.resume_file
        else:
            backup_file = self.output_dir / "everymac_backup.json"
        
        try:
            with open(backup_file, 'w', encoding='utf-8') as f:
                json.dump(self.results, f, ensure_ascii=False, indent=2)
            print(f"  💾 自動保存: {len(self.results)}レコード")
        except Exception as e:
            print(f"  ⚠ 自動保存失敗: {e}")
    
    def save_json(self, filename="everymac_data.json"):
        """JSON形式で保存"""
        output_path = self.output_dir / filename
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, ensure_ascii=False, indent=2)
        print(f"\n✓ JSON保存完了: {output_path}")
        print(f"  総レコード数: {len(self.results)}")
        return output_path
    
    def save_csv(self, filename="everymac_data.csv"):
        """CSV形式で保存"""
        if not self.results:
            return
        
        output_path = self.output_dir / filename
        
        fieldnames = [
            'index', 'model_id', 'model_name', 'device_type', 'url',
            'introduction_date', 'discontinued_date',
            'processor_speed', 'ram', 'storage', 'display',
            'battery_life', 'dimensions', 'weight',
            'model_number', 'order_number', 'os',
            'main_image', 'total_specs', 'status', 'scraped_at'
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
        error = sum(1 for r in self.results if r.get('status') in ['error', 'timeout'])
        
        # デバイスタイプ別の集計
        device_counts = {}
        for r in self.results:
            if r.get('status') == 'success':
                device_type = r.get('device_type', 'Unknown')
                device_counts[device_type] = device_counts.get(device_type, 0) + 1
        
        # 画像ダウンロード統計
        images_downloaded = sum(
            len(r.get('image_paths', {})) 
            for r in self.results 
            if r.get('status') == 'success'
        )
        
        return {
            'total': total,
            'success': success,
            'error': error,
            'success_rate': f"{success/total*100:.1f}%" if total > 0 else "0%",
            'device_counts': device_counts,
            'images_downloaded': images_downloaded
        }


def main():
    """メイン実行"""
    
    print("=" * 70)
    print("EveryMac.com Apple Devices スクレイパー")
    print("=" * 70)
    print()
    print("📋 実行設定:")
    print(f"  入力CSV: {INPUT_CSV}")
    print(f"  スクレイピング範囲: {START_INDEX} ~ {END_INDEX}")
    print(f"  リクエスト間隔: {REQUEST_DELAY}秒")
    print(f"  画像ダウンロード: {'有効' if DOWNLOAD_IMAGES else '無効'}")
    print(f"  レジュームモード: {'有効' if RESUME_MODE else '無効'}")
    print()
    
    # スクレイパーを初期化
    if RESUME_MODE:
        scraper = EveryMacScraper(
            download_images=DOWNLOAD_IMAGES,
            resume_file=RESUME_FILE
        )
    else:
        scraper = EveryMacScraper(
            download_images=DOWNLOAD_IMAGES
        )
    
    print(f"  出力先: {scraper.output_dir}")
    
    # 実行
    scraper.scrape_from_csv(INPUT_CSV, START_INDEX, END_INDEX, REQUEST_DELAY)
    
    # 保存
    scraper.save_json()
    scraper.save_csv()
    
    # 統計
    print("\n" + "=" * 70)
    print("📊 結果:")
    print("=" * 70)
    stats = scraper.get_statistics()
    
    print(f"総件数: {stats['total']}")
    print(f"成功: {stats['success']}")
    print(f"エラー: {stats['error']}")
    print(f"成功率: {stats['success_rate']}")
    print(f"画像ダウンロード数: {stats['images_downloaded']}")
    
    if stats['device_counts']:
        print("\nデバイスタイプ別:")
        for device_type, count in stats['device_counts'].items():
            print(f"  {device_type}: {count}件")
    
    print("\n" + "=" * 70)
    print("💡 次回実行時のヒント:")
    print("=" * 70)
    print("• 全340件を取得する場合:")
    print("  → END_INDEX = 339 に変更")
    print()
    print("• 続きから実行する場合:")
    print("  → RESUME_MODE = True に変更")


if __name__ == "__main__":
    main()
