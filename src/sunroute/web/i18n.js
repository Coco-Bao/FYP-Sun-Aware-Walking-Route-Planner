/* Offline UI translations. Source place names remain separate from graph IDs. */
"use strict";
(function(root){
  const languages=["en","zh-Hant","zh-Hans"];
  const strings={
    title:["Sunroute · Walking routes","Sunroute · 步行路線","Sunroute · 步行路线"],
    headline:["Another way to walk","讓步行路線多一個選擇","让步行路线多一个选择"],
    subtitle:["Compare distance and direct sun across the city’s walking network.","比較距離與直曬，探索城市裡的步行路網。","比较距离与直晒，探索城市里的步行路网。"],
    language:["Display language","顯示語言","显示语言"],
    loading:["Loading network…","載入路網…","加载路网…"],
    plan:["Plan a walk","規劃一次步行","规划一次步行"],
    hint:["Search for a place, such as IFC or Hong Kong Station, or click a map label. Zoom in for more detail.","輸入地點，如 IFC、香港站；也可點擊地圖地名。放大可查看更詳細的地點。","输入地点，如 IFC、香港站；也可点击地图地名。放大可查看更详细的地点。"],
    origin:["Origin","起點","起点"],destination:["Destination","終點","终点"],
    originPlaceholder:["Search origin, e.g. IFC","搜尋起點，如 IFC","搜索起点，如 IFC"],
    destinationPlaceholder:["Search destination, e.g. Hong Kong Station","搜尋終點，如 香港站","搜索终点，如 香港站"],
    pick:["On map","圖上選","图上选"],
    swap:["Swap origin and destination ↕","交換起終點 ↕","交换起终点 ↕"],
    time:["Date and time · Hong Kong time","日期與時間 · 香港時間","日期与时间 · 香港时间"],
    horizonShadeInfo:["Shade at the selected time · {spacing} m sampling","所選時刻的陰影 · {spacing} m 取樣","所选时刻的阴影 · {spacing} m 取样"],
    environment:["Geographic context","地理環境","地理环境"],
    chooseDateTime:["Choose date and time","選擇日期與時間","选择日期与时间"],
    pickerTime:["Time","時間","时间"],today:["Today","今天","今天"],cancel:["Cancel","取消","取消"],applyTime:["Done","完成","完成"],
    pickerMonth:["Month","月份","月份"],pickerYear:["Year","年份","年份"],pickerHour:["Hour","小時","小时"],pickerMinute:["Minute","分鐘","分钟"],
    previousMonth:["Previous month","上一個月","上个月"],nextMonth:["Next month","下一個月","下个月"],quickTimes:["Quick times","常用時間","常用时间"],
    previousDay:["Previous day","前一天","前一天"],nextDay:["Next day","後一天","后一天"],
    noNearbyAccess:["No suitable ground-level access point within 30 m of {name}. Please choose a nearby place.","{name} 周邊 30 米內沒有合適的地面接入點，請選擇附近地點。","{name} 周边 30 米内没有合适的地面接入点，请选择附近地点。"],
    environmentInfo:["Parks, waterfront, piers, shoreline & water · LandsD","公園、海濱、碼頭、岸線與水體 · 地政總署","公园、海滨、码头、岸线与水体 · 地政总署"],
    alpha:["Sun-avoidance weight α","避曬權重 α","避晒权重 α"],
    alphaHint:["0 considers distance only; higher values give more weight to avoiding direct sun.","0 只比較距離；較高值更重視減少直曬。","0 只比较距离；较高值更重视减少直晒。"],
    shadePref:["Shade preference","避曬偏好","避晒偏好"],
    presetFastest:["Fastest","最快","最快"],
    presetBalanced:["Balanced","均衡","均衡"],
    presetCoolest:["Coolest","最涼爽","最凉爽"],
    customAlpha:["Custom α","自訂 α","自定义 α"],
    layers:["Layers","圖層","图层"],
    shadeRecommended:["Shade pick","避曬推薦","避晒推荐"],
    shadeRate:["Shade {pct}%","遮陰率 {pct}%","遮阴率 {pct}%"],
    routeProfile:["Sun exposure along your walk","沿途日曬","沿途日晒"],
    profileShade:["Shade","遮陰","遮阴"],
    fixedShelter:["Indoor / covered","室內／有蓋","室内／有盖"],
    profileRange:["{kind} · {start}–{end} · {length}","{kind} · {start}–{end} · {length}","{kind} · {start}–{end} · {length}"],
    profileSummary:["{route}: {shade} shade, {covered} indoor or covered, {sun} direct sun. {distance} from origin to destination.","{route}：遮陰 {shade}，室內或有蓋 {covered}，直曬 {sun}；起點至終點 {distance}。","{route}：遮阴 {shade}，室内或有盖 {covered}，直晒 {sun}；起点至终点 {distance}。"],
    walkMinutes:["{min} min","{min} 分鐘","{min} 分钟"],
    purpose:["Mode","用途","用途"],development:["Development demo","開發演示","开发演示"],evaluation:["Strict exposure evaluation","嚴格暴露評估","严格暴露评估"],
    compare:["Compare routes","比較兩條路線","比较两条路线"],
    limits:["Sources and limitations","來源與限制","来源与限制"],
    accessLimits:["Connections and entrances have not been field-verified. Access rules are checked at the query time; unknown rules are excluded. Elevator waits and changes during the walk are not modelled.","路網連接與入口尚未實地核驗。按查詢時刻檢查開放規則，未知規則預設排除；不計算升降機等待或到達時刻變化。","路网连接与入口尚未实地核验。按查询时刻检查开放规则，未知规则默认排除；不计算升降机等待或到达时刻变化。"],
    mapLimits:["The map uses local metric coordinates and Hong Kong Principal Datum elevations. This is a project development demo.","路網圖按本地米制座標繪製；高程保留香港主水平基準。此頁面用於專案開發演示。","路网图按本地米制坐标绘制；高程保留香港主水平基准。此页面用于项目开发演示。"],
    pickOrigin:["Click a map label to choose the origin","點擊地圖地名選擇起點","点击地图地名选择起点"],pickDestination:["Click a map label to choose the destination","點擊地圖地名選擇終點","点击地图地名选择终点"],
    zoomIn:["Zoom in","放大","放大"],zoomOut:["Zoom out","縮小","缩小"],reset:["Whole area","全區域","全区域"],
    buildings:["Show building footprints","顯示建築底面","显示建筑底面"],shade:["Show direct-sun classification","顯示道路直曬判定","显示道路直晒判定"],
    buildingInfo:["{count} buildings · simplified outlines","{count} 棟 · 簡化輪廓","{count} 栋 · 简化轮廓"],shadeInfo:["{spacing} m sampling · fixed-time model","{spacing} m 取樣 · 固定時刻模型","{spacing} m 取样 · 固定时刻模型"],
    mapAria:["Buildings, places, walking network, direct sun and planned routes","建築、地名、步行路網、道路直曬判定和規劃路線","建筑、地名、步行路网、道路直晒判定和规划路线"],
    shortest:["Shortest route","最短路線","最短路线"],candidate:["Sun-aware candidate","避曬候選","避晒候选"],buildingKey:["Buildings","建築底面","建筑底面"],sunlit:["Direct sun","直曬","直晒"],shaded:["Shade","遮陰","遮阴"],uncertain:["Uncertain","不確定","不确定"],north:["N ↑","北 ↑","北 ↑"],
    routeChange:["Route change","路線變化","路线变化"],unavailable:["Unavailable","未提供","未提供"],shareUnavailable:["Share unavailable","比例未提供","比例未提供"],
    unknownChange:["Sun-exposure change unknown","直曬變化未知","直晒变化未知"],reduction:["Less direct sun: {distance}","減少直曬：{distance}","减少直晒：{distance}"],detour:["Extra distance: {distance}","增加繞行：{distance}","增加绕行：{distance}"],unfinished:["Comparison incomplete","比較未完成","比较未完成"],
    mockEvidence:["Mock exposure results for testing only.","人工暴露結果，僅供測試。","人工暴露结果，仅供测试。"],computedEvidence:["Using a computed exposure snapshot.","使用計算暴露快照。","使用计算暴露快照。"],
    partialEvidence:["Exposure is incomplete. Unknown totals are unavailable; the candidate may use distance-only fallback.","暴露不完整；未知直曬顯示為未提供，候選可能使用長度回退。","暴露不完整；未知直晒显示为未提供，候选可能使用长度回退。"],entryEvidence:["Access points come from source data and have not been field-verified.","接入位置來自源資料，尚未現場核驗。","接入位置来自源数据，尚未现场核验。"],
    no_path:["No open route with complete sun exposure data connects these access points.","目前接入位置之間沒有日曬資料完整的開放路線。","当前接入位置之间没有日晒数据完整的开放路线。"],
    endpoint_unmatched:["The place or access point is unavailable. Please select again.","地點或接入位置不可用，請重新選擇。","地点或接入位置不可用，请重新选择。"],
    exposure_unavailable:["Exposure data is incomplete; strict evaluation is unavailable.","暴露資料不完整，無法進行嚴格評估。","暴露数据不完整，无法进行严格评估。"],
    coverageError:["Strict evaluation requires complete exposure for all {total} segments; {missing} are missing or failed. Use development mode for this snapshot.","嚴格評估要求全部 {total} 條分段都有完整暴露；目前 {missing} 條缺失或失敗。此快照請使用開發模式。","严格评估要求全部 {total} 条分段都有完整暴露；目前 {missing} 条缺失或失败。此快照请使用开发模式。"],
    mockError:["Strict evaluation rejects mock exposure. Use development mode.","嚴格評估不接受人工暴露，請使用開發模式。","严格评估不接受人工暴露，请使用开发模式。"],
    timeError:["The loaded baseline snapshot is for {time} Hong Kong time. Exposure data is not loaded for the selected time.","目前基線快照的香港時間為 {time}，所選時刻尚未載入暴露資料。","目前基线快照的香港时间为 {time}，所选时刻尚未加载暴露数据。"],
    invalid_input:["The query parameters or exposure snapshot do not match.","查詢參數或暴露快照不相符。","查询参数或暴露快照不匹配。"],failed:["Query failed","查詢失敗","查询失败"],
    ready:["Choose places and a time to compare routes.","選擇地點與時間後比較路線。","选择地点与时间后比较路线。"],
    noPlaces:["No place found. Try a Chinese or English name, or another spelling.","未找到地點，請嘗試中文、英文或其他名稱。","未找到地点，请尝试中文、英文或其他名称。"],searchError:["Place search is unavailable. Check the local service.","地點搜尋暫不可用，請檢查本地服務。","地点搜索暂不可用，请检查本地服务。"],
    ambiguous:["Several places have this name. Choose a suggestion.","有多個同名地點，請從建議中選擇。","有多个同名地点，请从建议中选择。"],chooseSuggestion:["Choose a specific place from the suggestions.","請從搜尋建議中選擇一個明確地點。","请从搜索建议中选择一个明确地点。"],
    changed:["The places have changed. Please select them again.","地點已更改，請重新選擇後比較。","地点已更改，请重新选择后比较。"],calculating:["Calculating routes…","正在計算路線…","正在计算路线…"],connectionError:["Cannot connect to the local route service. Check that it is running.","無法連接本地路線服務，請檢查服務是否仍在運行。","无法连接本地路线服务，请检查服务是否仍在运行。"],
    complete:["Comparison complete · {from} → {to}","比較完成 · {from} → {to}","比较完成 · {from} → {to}"],
    labelNote:["{shown} labels · Zoom in for detail; search all {total} places.","{shown} 個地名 · 放大查看更詳細地點；搜尋可查找全部 {total} 個地點。","{shown} 个地名 · 放大查看更详细地点；搜索可查找全部 {total} 个地点。"],
    facilities:["Facilities & POIs","設施與 POI","设施与 POI"],
    footbridge:["Footbridge","天橋","天桥"],subway:["Pedestrian subway","地下通道","地下通道"],indoor:["Indoor / covered walkway","室內／有蓋通道","室内／有盖通道"],
    station:["MTR station","港鐵車站","港铁车站"],transport:["Transport facility","交通設施","交通设施"],site:["Landmark / place","地標／場所","地标／场所"],building:["Building","建築","建筑"],street:["Street","街道","街道"],place:["Place","地點","地点"],
    artificial:["Mock network · mock exposure","人工路網 · 人工暴露","人工路网 · 人工暴露"],mockBadge:["Local network · mock exposure","本地路網 · 人工暴露","本地路网 · 人工暴露"],computedBadge:["Local network · computed exposure","本地路網 · 計算暴露","本地路网 · 计算暴露"],noExposure:["Local network · no exposure loaded","本地路網 · 暴露未接入","本地路网 · 暴露未接入"],
    versions:["Network {network}; exposure {exposure}.","路網 {network}；暴露 {exposure}。","路网 {network}；暴露 {exposure}。"],notLoaded:["Not loaded","未接入","未接入"],shadeError:["Route comparison is available, but the shade layer could not be loaded.","路網和路線比較可用，但道路遮蔭圖層載入失敗。","路网和路线比较可用，但道路遮荫图层加载失败。"],
    loadFailed:["Loading failed","載入失敗","加载失败"],loadError:["Map loading failed. Stop the old service and restart using start_map.cmd.","地圖載入失敗。請停止舊服務，再使用 start_map.cmd 重新啟動。","地图加载失败。请停止旧服务，再使用 start_map.cmd 重新启动。"],
    fileTitle:["Open the map using the launcher","請從啟動入口開啟地圖","请从启动入口打开地图"],fileIntro:["Close this page and double-click start_map.cmd in the project root. It starts the local service and opens your browser.","關閉此頁，雙擊專案根目錄的 start_map.cmd，它會啟動服務並自動開啟瀏覽器。","关闭此页，双击项目根目录的 start_map.cmd，它会启动服务并自动打开浏览器。"],fileLink:["Open the running local map","開啟已啟動的本地地圖","进入已启动的本地地图"],fileLimits:["Opening the HTML file directly cannot provide map data or route calculations.","直接開啟 HTML 檔案無法提供地圖資料和路線計算。","直接打开 HTML 文件无法提供地图数据和路线计算。"],fileBadge:["Use the launcher","請透過啟動入口開啟","请通过启动入口打开"],fileStatus:["Double-click start_map.cmd in the project root.","請雙擊專案根目錄 start_map.cmd。","请双击项目根目录 start_map.cmd。"]
  };
  // Character variants used in the source place/floor names; no invented translations.
  const variants="國国 際际 場场 廣广 環环 廈厦 樓楼 頭头 門门 灣湾 東东 華华 園园 號号 銀银 貿贸 碼码 鐵铁 橋桥 匯汇 車车 臺台 區区 幹干 輔辅 興兴 榮荣 樂乐 護护 棟栋 層层 輕轻 軌轨 會会 館馆 體体 藝艺 術术 舊旧 新新 龍龙 馬马 鳳凤 舖铺 舗铺 萬万 億亿 寶宝 豐丰 華华 達达 華华 聯联 聖圣 禮礼 麗丽 運运 通通 邊边 道道 總总 廠厂 務务 寫写 字字 縣县 鄉乡 蘭兰 船船 泊泊 碩硕 賢贤 傑杰 傳传 象象 後后 發发 髮发 臨临 時时 開开 關关 維维 羅罗 漢汉 寧宁 福福 壽寿 醫医 療疗 濟济 廣广 濱滨 海海 潔洁 溫温 實实 業业 經经 貨货 買买 賣卖 貴贵 費费 貸贷 資资 訊讯 電电 計计 學学 覺觉 觀观 覽览 領领 順顺 顯显 頤颐 錦锦 鑽钻 鋒锋 鋼钢 鑄铸 銅铜 鎮镇 鐘钟 錢钱 鋪铺 慶庆 憶忆 懷怀 愛爱 營营 燈灯 煙烟 爐炉 爭争 爾尔 瑪玛 環环 璽玺 環环 瑞瑞 甯宁 畫画 當当 療疗 盧卢 盡尽 盪荡 碩硕 碧碧 祿禄 禪禅 種种 稱称 積积 穩稳 窩窝 窪洼 窮穷 競竞 筆笔 節节 築筑 簡简 籌筹 籬篱 粵粤 糧粮 紅红 級级 純纯 紗纱 紙纸 素素 紹绍 結结 統统 絲丝 綠绿 緒绪 線线 緣缘 編编 緯纬 總总 繁繁 繡绣 義义 習习 翔翔 聲声 職职 聽听 聰聪 聯联 肅肃 致致 興兴 舉举 艦舰 蘇苏 蘊蕴 蘆芦 處处 虛虚 號号 蟲虫 衛卫 裏里 裡里 裝装 裕裕 製制 複复 視视 親亲 言言 記记 訪访 設设 許许 詩诗 誠诚 誼谊 語语 調调 證证 譽誉 賞赏 購购 贊赞 贏赢 趙赵 躍跃 軒轩 輝辉 輪轮 辦办 農农 遠远 遷迁 選选 郵邮 鄧邓 鄰邻 鄭郑 釋释 銘铭 銳锐 鋤锄 錄录 錫锡 鍾钟 鎖锁 鏡镜 長长 閣阁 閒闲 間间 閩闽 闊阔 階阶 陣阵 陳陈 陸陆 陽阳 隊队 際际 隱隐 雙双 雲云 靈灵 頂顶 項项 頁页 顧顾 風风 飛飞 飲饮 飯饭 餅饼 餘余 駿骏 騰腾 驊骅 驛驿 驪骊 驗验 體体 鬥斗 魚鱼 鳥鸟 鳴鸣 鴨鸭 鴻鸿 鵝鹅 鶴鹤 鷹鹰 麥麦 黃黄 齊齐 齒齿 齡龄 牆墙 彌弥 彥彦 徑径 復复 徵征 德德 恆恒 悅悦 惜惜 愉愉 愷恺 愿愿 慧慧 應应 戲戏 擴扩 擇择 擁拥 攝摄 數数 敘叙 斕斓 暉晖 曉晓 暢畅 機机 橫横 檢检 檯台 檳槟 櫻樱 櫃柜 歡欢 歲岁 殼壳 殿殿 殺杀 毅毅 決决 溝沟 滄沧 滙汇 滬沪 滿满 漁渔 漢汉 澤泽 濤涛 濶阔 濃浓 濕湿 濱滨 濟济 灝灏 獨独 獲获 現现 琴琴 璉琏 畢毕 睿睿 確确 礎础 神神 緊紧 離离 附附 蔭荫 曬晒 示示 例例 點点 亞亚 來来 倫伦 偉伟 僑侨 儷俪 兒儿 創创 動动 勝胜 勞劳 勵励 協协 卻却 啟启 圓圆 團团 堅坚 堯尧 塢坞 壓压 奧奥 奮奋 娛娱 婦妇 孫孙 審审 島岛 廁厕 廟庙 廬庐 慇殷 戶户 揚扬 擺摆 晉晋 書书 極极 槍枪 標标 樹树 歐欧 歷历 氣气 測测 無无 燦灿 獄狱 瑋玮 瑤瑶 監监 盤盘 眾众 祐佑 紀纪 約约 納纳 紐纽 細细 終终 綜综 網网 緻致 纜缆 聞闻 荊荆 莊庄 萊莱 薈荟 諾诺 謀谋 譚谭 變变 財财 賀贺 賓宾 賚赉 賦赋 賽赛 軍军 連连 遊游 鏞镛 險险 雛雏 靜静 頓顿 顏颜 馮冯 駐驻 騏骐 龕龛";
  const simplified=Object.fromEntries(variants.split(" ").map(pair=>Array.from(pair)));
  function toSimplified(value){return Array.from(value||"",c=>simplified[c]||c).join("");}
  function translate(language,key,params={}){
    if(!strings[key])throw Error("Missing translation: "+key);
    const index=Math.max(0,languages.indexOf(language));
    return strings[key][index].replace(/\{(\w+)\}/g,(_,name)=>String(params[name]??""));
  }
  function placeName(place,language){
    const name=place.name||place.name_en||"";
    if(language==="en")return place.name_en||name;
    if(language==="zh-Hans")return toSimplified(name);
    return name.replace(/示例地点/g,"示例地點");
  }
  function chooseLanguage(saved,preferred){
    if(languages.includes(saved))return saved;
    const hint=(preferred||"").toLowerCase();
    return hint.startsWith("zh")?(/hant|hk|tw|mo/.test(hint)?"zh-Hant":"zh-Hans"):"en";
  }
  const api={languages,strings,translate,toSimplified,placeName,chooseLanguage};
  root.SunrouteI18n=api;if(typeof module!=="undefined")module.exports=api;
})(globalThis);
