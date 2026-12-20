# 駅アクセスデータの手法メモ（概算）

作成日：2026-12-12。箱根駅伝Fabricコンテスト用。「関東の主要駅から降りる駅までの電車所要時間＋降りる駅から観戦地点（点群435点）までの徒歩時間・標高差」を付けるためのデータ。

## ファイル

- `stations_course.csv`（20駅）：降りる駅。大手町・品川・蒲田・京急蒲田・鶴見市場・横浜・保土ケ谷・戸塚・藤沢・辻堂・茅ヶ崎・平塚・大磯・二宮・国府津・小田原・箱根湯本・大平台・宮ノ下・小涌谷。
- `stations_major.csv`（10駅）：出発の主要駅。東京・品川・新宿・池袋・上野・横浜・川崎・大宮・千葉・八王子。
- `train_time_estimates.csv`（200行）：主要駅10 × 降りる駅20 の電車所要時間（分）。
- `point_station_walk.csv`（1,305行）：点群435点それぞれについて、直線距離で近い降りる駅3つまでの徒歩時間・標高差。

## 手法と限界（記事に明記すること）

- 電車所要時間は**概算**。5分刻みに丸めた乗車時間のみで、**乗り換え・待ち時間は含まない**。1月2日朝（休日ダイヤ）の時間帯を想定したが、ダイヤそのものは使っていない。
- 基本は在来線・小田急ロマンスカーの時間。新幹線が速い組み合わせ（東京・品川→小田原・箱根湯本）は basis 列に新幹線の時間を併記した。
- 徒歩距離は直線距離 × 1.3（迂回係数）の推定。徒歩時間は分速80mで割ったもの。実際の道順・信号・坂のきつさは含まない。
- 標高は OpenTopoData の SRTM 90m メッシュ。数mの誤差がある。elev_diff_m = 点の標高 − 駅の標高（正なら駅から登る）。
- 駅座標は OpenStreetMap Nominatim で取得し、表示名が駅であることを確認した。藤沢駅は通常検索で茨城県の藤沢駅を返したため、表示範囲を指定して取り直した（「藤沢駅橋上化」の地点）。辻堂駅も初回は富山県の室堂駅を返したため、茅ヶ崎市を指定して取り直した。
- 点から近い駅3つのうち、2位・3位は直線距離が大きく徒歩圏でない場合がある（例：大手町付近の点では2位が品川で直線7km）。使うときは徒歩時間で絞ること。

## 検索で確認した組み合わせ（39件）

basis 列に「検索で確認」と書いたもの。残り161件は、確認済みの値から経路の積み上げで推定し「推定」と明記した。

- 東京→横浜・戸塚・藤沢・辻堂・茅ヶ崎・平塚・大磯・国府津・小田原・箱根湯本
- 品川→横浜・戸塚・藤沢・辻堂・茅ヶ崎・平塚・小田原
- 新宿→藤沢・辻堂・茅ヶ崎・平塚・小田原・箱根湯本
- 上野→藤沢・辻堂・国府津
- 横浜→品川・戸塚・藤沢・茅ヶ崎・平塚・大磯・小田原
- 川崎→品川・横浜・小田原
- 大宮→藤沢、千葉→藤沢、八王子→藤沢

主な確認値：東京→小田原 東海道線78分・新幹線33〜35分／新宿→小田原 ロマンスカー70分／新宿→箱根湯本 ロマンスカー約80分（最速75分）／東京→箱根湯本 在来線約95〜110分・新幹線経由約60分／東京→藤沢47分・辻堂49〜51分・茅ヶ崎53〜55分・平塚56〜60分・大磯63分／横浜→平塚約30分・小田原約58分／品川→小田原71分／川崎→小田原62分／藤沢→大宮約80分・千葉約100分・八王子約75分。

## 出典URL

- NAVITIME 東京→小田原：https://www.navitime.co.jp/route/comparison?orvNodeCode=00006668&dnvNodeCode=00003742
- NAVITIME 新宿→小田原 時刻表：https://www.navitime.co.jp/diagram/depArrTimeList?departure=00004254&arrival=00003742&line=00000686&updown=1&date=2025-11-19&hour=10
- 駅探 東京→箱根湯本：https://ekitan.com/transit/route/sf-2590/st-2792
- 駅探 東海道線 停車駅一覧（小田原発上野行き）：https://ekitan.com/timetable/railway/train?sf=2093&tx=500110-1255300-1570E&dw=2&dt=&departure=0901&SFF=149-13&d=1
- JR東日本 時刻表 品川−小田原：https://timetables.jreast.co.jp/2611/train/020/021171.html
- 湘南7エリア比較（茅ヶ崎・辻堂・藤沢の東京・品川・新宿までの時間）：https://uminosoba.com/shonan-7-areas/
- 湘南移住（藤沢・辻堂・茅ヶ崎・平塚・大磯の東京までの時間）：https://www.higashikaigan.com/blog/entry-835055/
- 小田急ロマンスカー完全ガイド（新宿〜小田原・箱根湯本）：https://furusato.sbigroup.jp/entry/2026/01/30/125100
- 東京から箱根へのアクセス（新宿・東京→箱根湯本）：https://hakonekanagawa.com/ja/getting-here/
- 平塚駅の住みやすさ（横浜・品川・東京・新宿・小田原までの時間）：https://kagutsuki.com/mie/articles/1000
- 藤沢駅訪問記（大宮・千葉・八王子・横浜・新宿・小田原までの時間）：https://ameblo.jp/ra-tana/entry-12865677772.html

## 運賃（train_fare_estimates.csv、2026-12-13追加）

- `train_fare_estimates.csv`（200行）：主要駅10 × 降りる駅20 の大人・片道・IC運賃の概算。`train_time_estimates.csv` と同じ組み合わせ・同じ順序。10円単位に丸めた。
- **通常運賃のみ**。ロマンスカーの特急料金・新幹線料金は含めない（所要時間は在来線・ロマンスカー基準だが、運賃は普通列車・急行列車の乗車券分だけ）。グリーン料金も含めない。
- 経路は所要時間行列の basis に合わせた（新宿・池袋→小田原・箱根湯本は小田急、八王子→小田原は横浜線＋小田急町田乗換、京急蒲田・鶴見市場は京急、その他はJR）。
- JR東日本は2026-03-14に運賃改定済み。確認値は改定後の値を使った（改定前のページが検索結果に混ざるので注意。例：東京→小田原は改定前1,518円→改定後1,595円）。
- 箱根湯本より先は箱根登山鉄道の運賃を足した（小田原から：箱根湯本360円・大平台510円・宮ノ下670円・小涌谷710円。登山鉄道の運賃表は距離区分制で、小田原→大平台9.9km・宮ノ下12.1km・小涌谷13.4kmから算出）。
- 同一駅（品川→品川、横浜→横浜）は0円。

### 検索で確認した組み合わせ（20件）

basis 列に「検索で確認」と書いたもの。残り180件は、確認済みの値とJRの距離区分・各社運賃表から推定し「推定」と明記した。

- 東京→横浜528円・戸塚803円・藤沢1,034円・茅ヶ崎1,034円・平塚1,221円・大磯1,221円・小田原1,595円・箱根湯本1,955円（JR東京→小田原1,595円＋登山鉄道小田原→箱根湯本360円の合算）
- 品川→京急蒲田230円・鶴見市場277円（京急）
- 新宿→藤沢1,034円（JR湘南新宿ライン。小田急経由は607円と安いが、所要時間行列の経路に合わせてJRの値を採用）・茅ヶ崎1,221円（JR）・小田原901円（小田急・特急料金含まず）・箱根湯本1,270円（小田急＋登山鉄道・特急料金含まず）
- 横浜→戸塚253円・藤沢440円・小田原1,034円
- 川崎→小田原1,221円、千葉→小田原2,420円、八王子→小田原948円（横浜線＋小田急）

推定の手がかりにした改定前値（そのままは使っていない）：横浜→茅ヶ崎506円、池袋→茅ヶ崎1,166円、大宮→小田原1,980円（いずれも2026年2月時点のページ）。改定後の距離区分（例：61〜70km=1,221円、81〜90km=1,595円）から推定した。

### 運賃の出典URL

- NAVITIME 東京→小田原：https://www.navitime.co.jp/en/transfer/searchlist?orvStationName=%E6%9D%B1%E4%BA%AC&orvStationCode=00006668&dnvStationName=%E5%B0%8F%E7%94%B0%E5%8E%9F&dnvStationCode=00003742&defaultCondition=0
- 駅探 小田原→東京：https://ekitan.com/transit/fare/sf-1759/st-2590
- JR東日本運賃改定（2026-03-14）の解説：https://train-writer.jp/news-column/21851/ ／ https://tairayukiblog.hatenablog.jp/entry/2026/01/21/054753
- 駅探 平塚→東京：https://ekitan.com/transit/fare/sf-2928/st-2590
- 駅探 東京→大磯：https://ekitan.com/transit/fare/sf-2590/st-1686
- 東京→横浜の運賃：https://matcha-jp.com/jp/1950 ／ https://www.access-ticket.com/air-access/tokyo-yokohama/
- 横浜→小田原・藤沢：https://wakasama1201.com/hakone-autumn-daytrip-plan/ ／ https://www.sabiki-master.site/yokohama-fujisawa-odawara-tokaido-line-suspended/
- 駅探 横浜→戸塚：https://ekitan.com/transit/fare/sf-3260/st-2619
- 駅探 新宿→小田原：https://ekitan.com/transit/fare/sf-2334/st-1759
- 駅探 新宿→藤沢：https://ekitan.com/transit/fare/sf-2334/st-2950
- 駅探 新宿→茅ヶ崎：https://ekitan.com/transit/fare/sf-2334/st-2521
- 新宿・東京→箱根湯本：https://hakonekanagawa.com/ja/getting-here/
- 駅探 川崎→小田原：https://ekitan.com/transit/fare/sf-1911/st-1759
- 駅探 千葉→小田原：https://ekitan.com/transit/fare/sf-2532/st-1759
- 駅探 八王子→小田原：https://ekitan.com/transit/route/sf-2803/st-1759
- NAVITIME 品川→鶴見市場：https://www.navitime.co.jp/transfer/searchlist?orvStationName=品川&dnvStationName=鶴見市場&orvStationCode=00007825&dnvStationCode=00006387&defaultCondition=0
- 駅探 品川→京急蒲田：https://ekitan.com/transit/section/sf-2236/st-2049
- NAVITIME 小田原→箱根湯本：https://www.navitime.co.jp/transfer/searchlist?orvStationCode=00003742&dnvStationCode=00007491&defaultCondition=0
- 箱根登山鉄道 運賃表：https://www.hakonenavi.jp/_wp/wp-content/uploads/2022/09/ccfe8e67953b43a8c39d50fe669986a2.pdf

## 降りる駅の追加（2026-12-13）

コース沿いで抜けていた5駅を追加し、降りる駅は20駅→25駅になった。出発駅に川崎を選んでも降りる駅として川崎が出てこなかった問題への対応。

- 追加駅：大森（JR京浜東北線、35.5890054, 139.7281749、標高18m）、川崎（JR東海道線、35.5314039, 139.6968929、13m）、鶴見（JR京浜東北線、35.5083148, 139.6759760、13m）、東神奈川（JR京浜東北線・横浜線、35.4779164, 139.6333737、10m）、鴨宮（JR東海道線、35.2757379, 139.1802438、17m）。
- 座標は Nominatim で駅フィーチャ（station / train_station）を確認して取得した。通常検索ではバス停等が返る駅があったため、英語名クエリ（Kawasaki Station、Tsurumi Station Yokohama）や表示範囲指定（大森・鴨宮）で取り直した。標高は OpenTopoData SRTM 90m。
- `train_time_estimates.csv` と `train_fare_estimates.csv` に主要駅10×追加5駅＝各50行を追加（各250行）。既存200行の値は変更していない。基準は従来通り：所要時間は5分刻み概算・在来線基準・乗り換え待ち時間含まず、運賃は大人片道IC運賃概算を10円単位に丸め・特急料金含まず・JR基準・2026-03-14改定後の値。同一駅（川崎→川崎）は0分0円。
- `point_station_walk.csv` は25駅で再計算した（435点×近い駅3つ＝1,305行）。追加駅が最寄り（rank=1）になる点は、大森15点・川崎13点・鶴見13点・東神奈川13点・鴨宮14点。

### 検索で確認した組み合わせ（追加分）

所要時間11件・運賃10件を basis に「検索で確認」と書いた。残りは確認済みの値と近隣駅の既存値からの積み上げで「推定」と明記した。

- 東京→川崎 17〜18分・IC341円／品川→川崎 8〜9分・IC253円／新宿→川崎 約34〜38分・440円／横浜→川崎 東海道線8分・きっぷ260円／川崎→川崎 0分0円（同一駅）
- 東京→大森 17〜19分・IC253円
- 東京→鶴見 京浜東北線約31〜32分・440円
- 横浜→東神奈川 3分・IC155円
- 東京→鴨宮 約78〜81分・IC1,595円／川崎→鴨宮 約59〜63分・きっぷ1,230円（改定後）／横浜→鴨宮 49〜51分（運賃は改定前の990円しか確認できなかったため、改定後の距離区分から1,030円と推定）

### 追加分の出典URL

- 駅探 東京→川崎：https://ekitan.com/transit/fare/sf-2590/st-1911
- NAVITIME 東京→川崎：https://www.navitime.co.jp/transfer/searchlist?orvStationCode=00006668&dnvStationCode=00005203&defaultCondition=0
- 駅探 横浜→川崎：https://ekitan.com/transit/first/sf-3260/st-1911
- 駅探 大森→東京：https://ekitan.com/transit/fare/sf-1730/st-2590
- 駅探 横浜→東神奈川：https://ekitan.com/transit/fare/sf-3260/st-2856
- 駅探 東京→鴨宮：https://ekitan.com/transit/route/sf-2590/st-1899
- 駅探 東京→鶴見：https://ekitan.com/transit/fare/sf-2590/st-2573
- 駅探 品川→川崎：https://ekitan.com/transit/fare/sf-2236/st-1911
- 駅探 横浜→鴨宮：https://ekitan.com/transit/fare/sf-3260/st-1899
- 駅探 川崎→鴨宮：https://ekitan.com/rail-company/2/fare/sf-1911/st-1899
- 駅探 新宿→川崎：https://ekitan.com/transit/fare/sf-2334/st-1911
