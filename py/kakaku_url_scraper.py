#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
価格.com URL指定スクレイパー
指定したURLリストから製品スペックと画像を取得
"""

# ============================================================
# 🔧 実行設定（ここを編集してください）
# ============================================================

# スクレイピング対象のURLリスト
TARGET_URLS = [
    "https://kakaku.com/item/K0001433698/spec/#tab",
    "https://kakaku.com/item/K0001477210/spec/#tab",
    "https://kakaku.com/item/K0001394520/spec/#tab",
    "https://kakaku.com/item/J0000044604/spec/#tab",
    "https://kakaku.com/item/K0001600441/spec/#tab",
    "https://kakaku.com/item/K0001637404/spec/#tab",
    "https://kakaku.com/item/J0000013889/spec/#tab",
    "https://kakaku.com/item/K0001578758/spec/#tab",
]

# オプション設定
DOWNLOAD_IMAGES = True   # 画像ダウンロード（True=有効, False=無効）
REQUEST_DELAY = 2.0      # リクエスト間隔（秒）推奨: 2.0以上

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

class KakakuUrlScraper:
    """価格.com URL指定スクレイパー"""
    
    # 季節から月への変換マッピング
    SEASON_TO_DATE = {
        '春': '03-01',
        '夏': '06-01', 
        '秋': '09-01',
        '冬': '12-01',
    }
    
    def __init__(self, output_dir=None, download_images=True):
        base_dir = Path(__file__).resolve().parent.parent
        default_output = base_dir / "data" / "kakaku_url"
        self.output_dir = Path(output_dir) if output_dir else default_output
        self.output_dir.mkdir(exist_ok=True, parents=True)
        
        self.image_dir = self.output_dir / "images"
        self.image_dir.mkdir(exist_ok=True)
        
        self.download_images = download_images
        self.results = []
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'ja,en-US;q=0.9,en;q=0.8',
        }
    
    def extract_item_id(self, url):
        """URLからItem ID（K0001433698等）を抽出"""
        match = re.search(r'/item/([KJ]\d+)/', url)
        if match:
            return match.group(1)
        return None
    
    def parse_release_date(self, date_str):
        """発売日を日付形式に変換"""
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
            
            filename = f"{kakakucom_id}_{image_type}{ext}"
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
        
        # パターン1: p-main_thumb-main-img（スマホページ）
        main_img = soup.find('img', class_='p-main_thumb-main-img')
        
        # パターン2: js-prdimg
        if not main_img:
            main_img = soup.find('img', {'id': 'js-prdimg'})
        
        # パターン3: productimageを含むsrc（タブレット等）
        if not main_img:
            all_images = soup.find_all('img')
            for img in all_images:
                src = img.get('src', '')
                # productimage/l/ を含む画像を探す
                if 'productimage/l/' in src or 'productimage/fullscale/' in src:
                    main_img = img
                    break
        
        # メイン画像をダウンロード
        if main_img:
            img_url = main_img.get('src') or main_img.get('data-src')
            if img_url:
                path = self.download_image(img_url, kakakucom_id, 'main')
                if path:
                    image_paths['main'] = path
        
        return image_paths
    
    def scrape_url(self, url, retry=3):
        """指定URLをスクレイピング"""
        kakakucom_id = self.extract_item_id(url)
        
        if not kakakucom_id:
            return {
                'kakakucom_id': None,
                'variant_index': 0,
                'variant_name': '',
                'carrier': '',
                'url': url,
                'status': 'error',
                'error': 'Invalid URL format'
            }
        
        for attempt in range(retry):
            try:
                response = requests.get(url, headers=self.headers, timeout=30)
                response.encoding = 'shift_jis'
                
                if response.status_code == 404:
                    return {
                        'kakakucom_id': kakakucom_id,
                        'variant_index': 0,
                        'variant_name': '',
                        'carrier': '',
                        'url': url,
                        'status': 'not_found'
                    }
                
                response.raise_for_status()
                
                soup = BeautifulSoup(response.text, 'html.parser')
                data = self._extract_specs(soup, kakakucom_id, url)
                
                # 画像をダウンロード
                if self.download_images:
                    image_paths = self._download_product_images(soup, kakakucom_id)
                    data['image_paths'] = image_paths
                
                print(f"✓ {kakakucom_id}: {data.get('product_name', 'N/A')[:50]} - {len(data.get('all_specs', {}))} specs")
                return data
                
            except requests.exceptions.Timeout:
                print(f"⚠ {kakakucom_id}: Timeout (attempt {attempt + 1}/{retry})")
                if attempt < retry - 1:
                    time.sleep(2)
                    continue
                return {
                    'kakakucom_id': kakakucom_id,
                    'variant_index': 0,
                    'variant_name': '',
                    'carrier': '',
                    'url': url,
                    'status': 'timeout'
                }
            except Exception as e:
                print(f"✗ {kakakucom_id}: {str(e)}")
                return {
                    'kakakucom_id': kakakucom_id,
                    'variant_index': 0,
                    'variant_name': '',
                    'carrier': '',
                    'url': url,
                    'status': 'error',
                    'error': str(e)
                }
    
    def _extract_specs(self, soup, kakakucom_id, url):
        """スペックデータを抽出（複数テーブル形式対応）"""
        data = {
            'kakakucom_id': kakakucom_id,
            'variant_index': 0,
            'variant_name': '',
            'carrier': '',
            'url': url,
            'status': 'success',
            'scraped_at': datetime.now().isoformat()
        }
        
        # 製品名（複数パターンを試す）
        title = soup.find('h2', {'id': 'productName'})
        if not title:
            title = soup.find('h2')
        if not title:
            title = soup.find('h1')
        
        if title:
            data['product_name'] = title.get_text(strip=True)
        
        # メーカー・シリーズ
        # メーカー（カテゴリ問わず pdf_ma= を含むリンク、itemprop、スペック表の項目を順に確認）
        maker_link = soup.find('a', href=lambda x: x and 'pdf_ma=' in x)
        maker_text = maker_link.get_text(strip=True) if maker_link else ''
        
        if not maker_text:
            brand_node = soup.find(attrs={'itemprop': 'brand'})
            if brand_node:
                maker_text = brand_node.get_text(strip=True)
        
        data['maker'] = maker_text
        
        series_link = soup.find('a', href=lambda x: x and '/keitai/smartphone/?pdf_se=' in x)
        if series_link:
            data['series'] = series_link.get_text(strip=True)
        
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
        
        # 詳細スペック - 複数のテーブル形式に対応
        detailed_specs = {}
        
        # パターン1: p-hikakuTbl（スマホページ）
        hikaku_table = soup.find('table', class_='p-hikakuTbl')
        if hikaku_table:
            detailed_specs = self._extract_hikaku_table(hikaku_table)
        
        # パターン2: specTable（一般製品ページ）
        if not detailed_specs:
            spec_table = soup.find('table', class_='specTable')
            if spec_table:
                detailed_specs = self._extract_spec_table(spec_table)
        
        # パターン3: tblBorderGray（タブレット等）
        if not detailed_specs:
            border_table = soup.find('table', class_='tblBorderGray')
            if border_table:
                detailed_specs = self._extract_border_table(border_table)
        
        data['basic_specs'] = basic_specs
        data['detailed_specs'] = detailed_specs
        
        # 全スペックを統合
        all_specs = {**basic_specs, **detailed_specs}
        data['all_specs'] = all_specs
        data['total_specs'] = len(all_specs)
        
        # 主要スペック（複数のキー名に対応）
        release_date_raw = all_specs.get('基本仕様.発売日', all_specs.get('発売日', ''))
        data['release_date_raw'] = release_date_raw
        data['release_date'] = self.parse_release_date(release_date_raw)
        
        if not data.get('maker'):
            data['maker'] = all_specs.get('メーカー', all_specs.get('メーカー名', ''))
        
        # OS
        data['os'] = all_specs.get('基本仕様.OS種類', 
                                   all_specs.get('OS種類', 
                                   all_specs.get('OS', '')))
        
        # CPU
        data['cpu'] = all_specs.get('基本仕様.CPU', 
                                    all_specs.get('CPU', ''))
        
        # バッテリー
        data['battery'] = all_specs.get('基本仕様.バッテリー容量', 
                                       all_specs.get('バッテリー容量', 
                                       all_specs.get('バッテリー性能', '')))
        
        # ディスプレイ
        data['display_size'] = all_specs.get('画面性能.画面サイズ', 
                                            all_specs.get('画面サイズ', ''))
        
        # カメラ
        data['camera_rear'] = all_specs.get('カメラ.カメラ', 
                                           all_specs.get('背面カメラ', 
                                           all_specs.get('カメラ', '')))
        
        # 重量
        data['weight'] = all_specs.get('サイズ・質量.重量', 
                                      all_specs.get('重量', ''))
        
        return data
    
    def _extract_hikaku_table(self, hikaku_table):
        """p-hikakuTbl形式のテーブルからスペックを抽出"""
        detailed_specs = {}
        rows = hikaku_table.find_all('tr')
        current_category = None
        
        for row in rows:
            th = row.find('th')
            tds = row.find_all('td')
            
            if th and len(tds) > 0:
                th_class = th.get('class', [])
                key = th.get_text(strip=True)
                value = tds[0].get_text(strip=True) if tds else ''
                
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
    
    def _extract_spec_table(self, spec_table):
        """specTable形式のテーブルからスペックを抽出"""
        detailed_specs = {}
        rows = spec_table.find_all('tr')
        
        for row in rows:
            th = row.find('th')
            td = row.find('td')
            if th and td:
                key = th.get_text(strip=True)
                value = td.get_text(strip=True)
                detailed_specs[key] = value
        
        return detailed_specs
    
    def _extract_border_table(self, border_table):
        """tblBorderGray形式のテーブルからスペックを抽出（2カラム×2構造）"""
        detailed_specs = {}
        rows = border_table.find_all('tr')
        
        for row in rows:
            cells = row.find_all(['th', 'td'])
            
            # 4カラム構造（2つのスペックが横並び）
            if len(cells) == 4:
                # 左側のスペック
                key1 = cells[0].get_text(strip=True)
                value1 = cells[1].get_text(strip=True)
                if key1 and value1:
                    detailed_specs[key1] = value1
                
                # 右側のスペック
                key2 = cells[2].get_text(strip=True)
                value2 = cells[3].get_text(strip=True)
                if key2 and value2:
                    detailed_specs[key2] = value2
            
            # 2カラム構造（通常のkey-value）
            elif len(cells) == 2:
                key = cells[0].get_text(strip=True)
                value = cells[1].get_text(strip=True)
                if key and value:
                    detailed_specs[key] = value
        
        return detailed_specs
    
    def scrape_urls(self, urls, delay=2.0):
        """URLリストをスクレイピング"""
        print(f"🎯 スクレイピング開始: {len(urls)}件のURL")
        print(f"⏱️  リクエスト間隔: {delay}秒")
        print(f"📷 画像ダウンロード: {'有効' if self.download_images else '無効'}")
        print("-" * 70)
        
        for i, url in enumerate(urls):
            result = self.scrape_url(url)
            self.results.append(result)
            
            if i < len(urls) - 1:
                time.sleep(delay)
        
        return self.results
    
    def save_json(self, filename="kakaku_url_data.json"):
        """JSON形式で保存"""
        output_path = self.output_dir / filename
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, ensure_ascii=False, indent=2)
        print(f"\n✓ JSON保存完了: {output_path}")
        print(f"  総レコード数: {len(self.results)}")
        return output_path
    
    def save_csv(self, filename="kakaku_url_data.csv"):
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
    
    def save_detailed_csv(self, filename="kakaku_url_data_detailed.csv"):
        """詳細CSV（全スペック項目）"""
        if not self.results:
            return
        
        output_path = self.output_dir / filename
        
        # 全スペック項目を収集
        all_spec_keys = set()
        for result in self.results:
            if result.get('all_specs'):
                all_spec_keys.update(result['all_specs'].keys())
        
        # フィールド定義
        base_fields = [
            'kakakucom_id',
            'variant_index',
            'variant_name',
            'carrier',
            'product_name',
            'maker',
            'series',
            'release_date',
            'release_date_raw',
            'url',
            'status',
            'scraped_at'
        ]
        spec_fields = sorted(list(all_spec_keys))
        fieldnames = base_fields + spec_fields
        
        with open(output_path, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            
            for result in self.results:
                row = {
                    'kakakucom_id': result.get('kakakucom_id'),
                    'variant_index': result.get('variant_index'),
                    'variant_name': result.get('variant_name'),
                    'carrier': result.get('carrier'),
                    'product_name': result.get('product_name'),
                    'maker': result.get('maker'),
                    'series': result.get('series'),
                    'release_date': result.get('release_date'),
                    'release_date_raw': result.get('release_date_raw'),
                    'url': result.get('url'),
                    'status': result.get('status'),
                    'scraped_at': result.get('scraped_at')
                }
                # 全スペックを追加
                if result.get('all_specs'):
                    row.update(result['all_specs'])
                
                writer.writerow(row)
        
        print(f"✓ 詳細CSV保存完了: {output_path}")
        return output_path
    
    def get_statistics(self):
        """統計情報"""
        total = len(self.results)
        success = sum(1 for r in self.results if r.get('status') == 'success')
        not_found = sum(1 for r in self.results if r.get('status') == 'not_found')
        error = sum(1 for r in self.results if r.get('status') in ['error', 'timeout'])
        unique_models = len(set(r.get('kakakucom_id') for r in self.results if r.get('kakakucom_id')))
        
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
    
    print("=" * 70)
    print("価格.com URL指定スクレイパー")
    print("=" * 70)
    print()
    print(f"📋 スクレイピング対象: {len(TARGET_URLS)}件のURL")
    print(f"⏱️  リクエスト間隔: {REQUEST_DELAY}秒")
    print(f"📷 画像ダウンロード: {'有効' if DOWNLOAD_IMAGES else '無効'}")
    print()
    
    # スクレイパーを初期化
    scraper = KakakuUrlScraper(download_images=DOWNLOAD_IMAGES)
    
    # 実行
    scraper.scrape_urls(TARGET_URLS, delay=REQUEST_DELAY)
    
    # 保存
    scraper.save_json()
    scraper.save_csv()
    scraper.save_detailed_csv()
    
    # 統計
    print("\n" + "=" * 70)
    print("📊 結果:")
    print("=" * 70)
    stats = scraper.get_statistics()
    for key, value in stats.items():
        print(f"{key}: {value}")
    
    print("\n" + "=" * 70)
    print("💡 URLを追加する場合:")
    print("=" * 70)
    print("スクリプトの12-20行目のTARGET_URLSリストに追加してください")


if __name__ == "__main__":
    main()
