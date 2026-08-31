import {
  BarChart,
  Callout,
  Card,
  CardBody,
  CardHeader,
  Divider,
  Grid,
  H1,
  H2,
  H3,
  LineChart,
  PieChart,
  Pill,
  Row,
  Stack,
  Stat,
  Table,
  Text,
  UsageBar,
} from "cursor/canvas";

const h1Months = ["1月", "2月", "3月", "4月", "5月", "6月"];

const monthlyTon = {
  y2024: [844, 180, 644, 645, 769, 708],
  y2025: [876, 413, 776, 714, 808, 849],
  y2026: [1207, 702, 834, 1130, 1060, 981],
};

const monthlyTickets = {
  y2024: [2764, 991, 2755, 2607, 2758, 2451],
  y2025: [2559, 1693, 3090, 3321, 4539, 3687],
  y2026: [3476, 1858, 3037, 3391, 2942, 2654],
};

const laneTonShare = [
  { label: "美国", value: 4645, tone: "warning" as const },
  { label: "欧洲", value: 529, tone: "success" as const },
  { label: "加拿大", value: 317, tone: "danger" as const },
  { label: "中东", value: 142 },
  { label: "澳洲", value: 112 },
  { label: "东南亚", value: 98, tone: "danger" as const },
  { label: "其他", value: 73 },
];

const laneDeltaCategories = ["美国", "欧洲", "中东", "澳洲", "墨西哥", "日韩台", "俄印非", "加拿大", "东南亚"];
const laneTonDelta = [1461, 119, 24, 15, 4, 5, 6, -48, -17];

const laneGrowthCategories = ["美国", "欧洲", "加拿大", "澳洲", "日韩台"];
const laneTonYoy = [45.9, 29.1, -13.2, 16.0, 28.3];
const laneTicketYoy = [-10.7, 21.9, -30.7, -34.9, 78.5];

const avgWeightBefore = [252, 189, 200, 95, 289];
const avgWeightAfter = [412, 200, 250, 169, 208];

const evidencePie = [
  { label: "已证实", value: 3, tone: "success" as const },
  { label: "部分证实", value: 2, tone: "info" as const },
  { label: "高概率假设", value: 1, tone: "warning" as const },
  { label: "待验证", value: 3, tone: "danger" as const },
];

const pressureCategories = ["基准H1净增", "美国-10%", "美国-20%"];
const pressureNet = [1478, 1013, 548];

const laneRows = [
  ["美国", "4,645", "+45.9%", "11,285", "-10.7%", "252→412", "+1,461", "大货化主引擎"],
  ["欧洲", "529", "+29.1%", "2,648", "+21.9%", "189→200", "+119", "吨票同步健康增长"],
  ["加拿大", "317", "-13.2%", "1,268", "-30.7%", "200→250", "-48", "主力线优先止血"],
  ["中东", "142", "+20.4%", "715", "缺基数", "—→198", "+24", "增长但6月执行弱"],
  ["澳洲", "112", "+16.0%", "665", "-34.9%", "95→169", "+15", "吨涨票跌"],
  ["东南亚", "98", "-14.5%", "371", "缺基数", "—→264", "-17", "货量下滑且目标偏离"],
  ["墨西哥", "29", "+18.0%", "123", "缺基数", "—→232", "+4", "小基数培养"],
  ["日韩台", "24", "+28.3%", "116", "+78.5%", "289→208", "+5", "票增快于吨增"],
  ["俄印非", "20", "+47.1%", "167", "缺基数", "—→120", "+6", "小基数观察"],
];

const evidenceRows = [
  ["票均重上升是吨涨票跌主因", "已证实", "235→341kg，+45%；可量化贡献约+1,837吨", "持续监控重量分布而非只看平均值"],
  ["美国航线结构变化主导增长", "已证实", "美国增量1,461吨，约等于公司净增量99%", "拆到客户和产品，识别增量来源"],
  ["澳洲同样出现大货化", "已证实", "吨+16%，票-35%，票均重+78%", "判断是否主动产品策略或小票流失"],
  ["欧洲增长质量相对均衡", "部分证实", "吨+29%、票+22%，但无毛利和服务质量", "核验毛利/kg、时效、投诉"],
  ["大客户占比提升", "高概率假设", "平均票重和美国线变化支持，但无客户级数据", "计算Top10客户增量和集中度"],
  ["中小客户或小票客户流失", "待验证", "票数下降支持，但不能区分流失、降频或合票", "做客户留存与票重分桶"],
  ["客户合并发运导致票数下降", "待验证", "目前没有订单合并标记及件数数据", "检查同客户发运频次、件数和单票重量"],
  ["价格、时效或服务质量导致加线下滑", "待验证", "加拿大吨票双降，但缺报价、时效、投诉数据", "流失客户逐个归因"],
  ["新服务商推动大货增长", "部分证实", "新商票均重偏高，但新商口径互相冲突", "先统一引进/上线/出货口径"],
];

const dataAuditRows = [
  ["新服务商数量", "6家 / 明细相加8家 / 另一处15家", "严重", "分别定义引进、上线、实际出货"],
  ["新商贡献", "232.8吨428票 / 258吨498票", "严重", "按服务商ID和首票日期重算"],
  ["新商占比", "一处8.4%；按258÷5,914仅4.4%", "严重", "确认分母是否为外配货量而非总货量"],
  ["美国增量贡献", "产品分母93%；公司净增量分母约98.9%", "中等", "管理层口径建议采用公司净增量"],
  ["航线与公司汇总", "2026差约2.6吨；2025基数差约90吨", "中等", "建立航线汇总对账表"],
  ["部分2025票数", "中东、东南亚、墨西哥、俄印非缺失", "严重", "不得直接计算票数同比或客户流失"],
  ["6月目标表", "源表多组重复列，当前需人工映射", "中等", "规范月份、目标、实际为长表结构"],
];

const scenarioRows = [
  ["保守：H2与H1持平", "5,914", "11,828", "82.2%", "-2,558", "旺季未带来额外提升"],
  ["季节性：复制2025 H2/H1比率", "约7,785", "约13,699", "95.2%", "约-687", "现有趋势加正常旺季"],
  ["目标：完成全年14,386吨", "8,472", "14,386", "100%", "0", "H2同比2025需+45.1%"],
  ["冲刺：H2完成9,000吨", "9,000", "14,914", "103.7%", "+528", "需锁定大客户和旺季运力"],
];

const h2Months = ["7月", "8月", "9月", "10月", "11月", "12月"];
const h2MonthlyTotal = [1232, 1363, 1551, 1118, 1487, 1721];

/** 按2026 H1航线货量占比拆分H2月度吨数目标（合计8,472吨） */
const h2ByLane = {
  us: [968, 1069, 1218, 877, 1167, 1351],
  eu: [110, 122, 139, 100, 133, 154],
  ca: [66, 73, 83, 60, 80, 92],
  me: [30, 33, 37, 27, 36, 41],
  au: [23, 26, 29, 21, 28, 33],
  sea: [20, 23, 26, 19, 25, 29],
  other: [15, 17, 19, 14, 18, 21],
};

const h2LaneTotalRows = [
  ["美国", "78.5%", "6,650", "78.5%", "1,108", "大货化主引擎，需锁定旺季舱位"],
  ["欧洲", "8.9%", "758", "8.9%", "126", "健康样板，可适度加码"],
  ["加拿大", "5.4%", "454", "5.4%", "76", "止血线，目标偏保守"],
  ["中东", "2.4%", "204", "2.4%", "34", "增长线，盯6月执行短板"],
  ["澳洲", "1.9%", "160", "1.9%", "27", "吨涨票跌，防小票流失"],
  ["东南亚", "1.7%", "142", "1.7%", "24", "下滑线，需专项挽回"],
  ["其他", "1.2%", "104", "1.2%", "17", "墨西哥/日韩台/俄印非合计"],
];

const h2MonthLaneRows = [
  ["7月", "968", "110", "66", "30", "23", "20", "15", "1,232"],
  ["8月", "1,069", "122", "73", "33", "26", "23", "17", "1,363"],
  ["9月", "1,218", "139", "83", "37", "29", "26", "19", "1,551"],
  ["10月", "877", "100", "60", "27", "21", "19", "14", "1,118"],
  ["11月", "1,167", "133", "80", "36", "28", "25", "18", "1,487"],
  ["12月", "1,351", "154", "92", "41", "33", "29", "21", "1,721"],
  ["H2合计", "6,650", "758", "454", "204", "160", "142", "104", "8,472"],
];

/** 多元化情景：美国降至70%，欧洲/加拿大加码，降低集中风险 */
const h2ByLaneDiversified = {
  us: [861, 954, 1085, 783, 1041, 1204],
  eu: [148, 164, 186, 134, 178, 207],
  ca: [99, 109, 124, 89, 119, 138],
  rest: [124, 136, 156, 112, 149, 172],
};

/** 产品侧：仅有整柜/LTL目标，按同季节权重拆月（非吨数） */
const h2CabinetMonthly = [16, 17, 20, 14, 19, 22];
const h2LtlMonthly = [38, 43, 49, 35, 47, 54];

const requiredDataRows = [
  ["逐票订单明细", "运单、客户、航线、产品、实际/计费重、收入、成本、日期", "票重分布、客户贡献、利润桥接", "P0"],
  ["客户主数据", "客户ID、首单日期、行业、销售、状态、流失原因", "新增/留存/流失、Top客户集中度", "P0"],
  ["收入与毛利", "收入、采购成本、附加成本、赔付、毛利", "增长是否真正创造利润", "P0"],
  ["询盘报价漏斗", "询盘、报价、成交、未成交原因、响应时间", "定位转化率低的具体环节", "P0"],
  ["服务商绩效", "上线日期、价格、时效、异常、投诉、赔付、运力", "扩量/整改/淘汰服务商", "P1"],
  ["产品标签", "空海运、FBA、普货/带电、时效档、客户类型", "产品结构和大货化来源", "P1"],
  ["市场与运力", "市场运价、汇率、舱位、旺季限制", "预测和预算压力测试", "P2"],
];

export default function MidyearFullDiagnostic() {
  return (
    <Stack gap={22} style={{ padding: 20, maxWidth: 1180 }}>
      <Stack gap={6}>
        <H1>2026年中经营全面诊断</H1>
        <Text tone="secondary" size="small">
          当前数据可确认“发生了什么”，但只能部分解释“为什么”。本看板用更多可视化把结构、风险与证据等级拆开呈现。
        </Text>
      </Stack>

      <Grid columns={4} gap={12}>
        <Stat value="5,914吨" label="2026 H1货量" tone="success" />
        <Stat value="+33.3%" label="货量同比" tone="success" />
        <Stat value="17,358票" label="2026 H1票数" tone="warning" />
        <Stat value="-8.1%" label="票数同比" tone="danger" />
      </Grid>

      <Grid columns={4} gap={12}>
        <Stat value="341kg" label="票均重（去年235kg）" tone="info" />
        <Stat value="约99%" label="美国占公司净增量" tone="warning" />
        <Stat value="78.5%" label="美国占当前航线货量" />
        <Stat value="41.1%" label="全年目标完成进度" tone="danger" />
      </Grid>

      <Callout tone="warning" title="诊断结论">
        公司并非简单“业务增长”，而是发生了明显的结构迁移：票数减少约1,531票，但单票重量上升约45%，完全抵消票数损失并额外推高货量。
        这说明大货获取能力增强，同时也可能意味着客户与产品集中度上升。没有客户、毛利和服务质量数据前，不能直接下结论说“增长质量提高”。
      </Callout>

      <Divider />

      <H2>一、吨涨票跌：数学上到底由什么造成</H2>
      <Grid columns="1.15fr 1fr" gap={16}>
        <Card>
          <CardHeader>净增1,478吨的因素拆解</CardHeader>
          <CardBody>
            <BarChart
              categories={["票数减少效应", "票均重提升效应", "净货量变化"]}
              series={[{ name: "货量影响", data: [-360, 1837, 1478], tone: "info" }]}
              valueSuffix=" 吨"
              showValues
              height={240}
            />
            <Text tone="secondary" size="small">
              计算方法：先按2025票均重235kg估算2026票数对应货量，再与实际货量比较。横轴：影响因素；纵轴：货量变化（吨）。
            </Text>
          </CardBody>
        </Card>
        <Stack gap={10}>
          <Callout tone="danger" title="票数效应：-360吨">
            若票均重保持2025水平，减少1,531票会使货量下降约360吨。
          </Callout>
          <Callout tone="success" title="票均重效应：约+1,837吨">
            票均重由235kg升至341kg，增加的单票重量贡献约1,837吨。
          </Callout>
          <Callout tone="info" title="净结果：+1,478吨">
            票均重效应贡献了净增长的124%，票数减少抵消了约24%。核心问题不是“为什么货量涨”，而是“为什么货物越来越重、票越来越少”。
          </Callout>
        </Stack>
      </Grid>

      <Grid columns={2} gap={16}>
        <Card>
          <CardHeader>上半年月度货量（吨）</CardHeader>
          <CardBody>
            <LineChart
              categories={h1Months}
              series={[
                { name: "2024 H1", data: monthlyTon.y2024 },
                { name: "2025 H1", data: monthlyTon.y2025 },
                { name: "2026 H1", data: monthlyTon.y2026, tone: "success" },
              ]}
              valueSuffix=" 吨"
              showValues={false}
              height={230}
            />
            <Text tone="secondary" size="small">
              横轴：月份；纵轴：货量（吨）。来源：货量总数据，2024–2026年1–6月。
            </Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>上半年月度票数（票）</CardHeader>
          <CardBody>
            <LineChart
              categories={h1Months}
              series={[
                { name: "2024 H1", data: monthlyTickets.y2024 },
                { name: "2025 H1", data: monthlyTickets.y2025 },
                { name: "2026 H1", data: monthlyTickets.y2026, tone: "danger" },
              ]}
              valueSuffix=" 票"
              showValues={false}
              height={230}
            />
            <Text tone="secondary" size="small">
              横轴：月份；纵轴：票数（票）。5月同比少1,597票，6月少1,033票，是票数下降最明显的阶段。
            </Text>
          </CardBody>
        </Card>
      </Grid>

      <Grid columns={2} gap={16}>
        <Card>
          <CardHeader>月度票数同比缺口（票）</CardHeader>
          <CardBody>
            <BarChart
              categories={h1Months}
              series={[
                {
                  name: "2026相对2025票数差",
                  data: [917, 165, -53, 70, -1597, -1033],
                  tone: "danger",
                },
              ]}
              valueSuffix=" 票"
              showValues
              height={230}
            />
            <Text tone="secondary" size="small">
              横轴：月份；纵轴：票数差（票）。正值表示同比增加，负值表示同比减少。5–6月合计少2,630票。
            </Text>
          </CardBody>
        </Card>
        <Stack gap={12}>
          <H3>月度拐点</H3>
          <Grid columns={1} gap={10}>
            <Stat value="-35.2%" label="5月票数同比" tone="danger" />
            <Stat value="-28.0%" label="6月票数同比" tone="danger" />
            <Stat value="1,017吨" label="5–6月货量仍同比增加" tone="success" />
          </Grid>
          <Text tone="secondary" size="small">
            票数下滑集中在5–6月，而两个月货量合计仍高于去年。这进一步支持“后期大货化加速”，但是否由少数大客户、发运合并或产品切换造成，必须用逐票数据验证。
          </Text>
        </Stack>
      </Grid>

      <Divider />

      <H2>二、航线结构：增长来自哪里，风险藏在哪里</H2>

      <Grid columns="1fr 1.2fr" gap={16}>
        <Card>
          <CardHeader>2026 H1航线货量占比</CardHeader>
          <CardBody>
            <Stack gap={12}>
              <PieChart data={laneTonShare} donut size={220} />
              <Text tone="secondary" size="small">
                单位：吨。美国4,645吨占航线合计约78.5%，其余航线合计约21.5%。
              </Text>
            </Stack>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>航线货量集中度条带</CardHeader>
          <CardBody>
            <Stack gap={14}>
              <UsageBar
                total={5916}
                topLeftLabel="美国集中度 78.5%"
                topRightLabel="4,645 / 5,916 吨"
                segments={[
                  { id: "us", value: 4645, color: "orange" },
                  { id: "eu", value: 529, color: "green" },
                  { id: "ca", value: 317, color: "red" },
                  { id: "me", value: 142, color: "blue" },
                  { id: "au", value: 112, color: "purple" },
                  { id: "sea", value: 98, color: "yellow" },
                  { id: "other", value: 73, color: "gray" },
                ]}
              />
              <BarChart
                categories={laneDeltaCategories}
                series={[{ name: "同比增量", data: laneTonDelta }]}
                valueSuffix=" 吨"
                horizontal
                showValues
                height={260}
              />
              <Text tone="secondary" size="small">
                横轴：货量增量（吨）；纵轴：航线。美国单独贡献+1,461吨，接近公司净增量全部。
              </Text>
            </Stack>
          </CardBody>
        </Card>
      </Grid>

      <Grid columns={2} gap={16}>
        <Card>
          <CardHeader>主要航线：吨同比 vs 票同比（%）</CardHeader>
          <CardBody>
            <BarChart
              categories={laneGrowthCategories}
              series={[
                { name: "货量同比%", data: laneTonYoy, tone: "success" },
                { name: "票数同比%", data: laneTicketYoy, tone: "danger" },
              ]}
              valueSuffix="%"
              showValues
              height={250}
            />
            <Text tone="secondary" size="small">
              横轴：航线；纵轴：同比变化（%）。美国/澳洲呈现“吨涨票跌”；欧洲为双升；加拿大为双降。
            </Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>主要航线票均重变化（kg）</CardHeader>
          <CardBody>
            <BarChart
              categories={laneGrowthCategories}
              series={[
                { name: "2025票均重", data: avgWeightBefore, tone: "neutral" },
                { name: "2026票均重", data: avgWeightAfter, tone: "warning" },
              ]}
              valueSuffix=" kg"
              showValues
              height={250}
            />
            <Text tone="secondary" size="small">
              横轴：航线；纵轴：票均重（kg）。美国252→412kg、澳洲95→169kg，是大货化最明显的两条线。
            </Text>
          </CardBody>
        </Card>
      </Grid>

      <Table
        headers={["航线", "H1货量(吨)", "货量同比", "H1票数", "票数同比", "票均重kg", "增量吨", "诊断"]}
        rows={laneRows}
        rowTone={["success", "success", "danger", "warning", "warning", "danger", "neutral", "neutral", "neutral"]}
        columnAlign={["left", "right", "right", "right", "right", "right", "right", "left"]}
        striped
      />
      <Text tone="secondary" size="small">
        来源：基础货量数据与明细表；2025年部分航线票数缺失，因此这些航线不展示票数同比。美国对公司净增量贡献约98.9%。
      </Text>

      <Grid columns={3} gap={12}>
        <Card>
          <CardHeader trailing={<Pill size="sm" tone="warning">集中风险</Pill>}>美国</CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text size="small">占当前航线货量78.5%，货量+45.9%，票数-10.7%。</Text>
              <Text size="small">票均重252→412kg，是全司结构变化的核心。</Text>
              <Text tone="secondary" size="small">需要拆Top客户、产品和服务商，判断增长是否可持续。</Text>
            </Stack>
          </CardBody>
        </Card>
        <Card>
          <CardHeader trailing={<Pill size="sm" tone="success">健康样板</Pill>}>欧洲</CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text size="small">吨+29%、票+22%，票均重小幅提升。</Text>
              <Text size="small">当前最接近“客户覆盖和货量同步增长”的航线。</Text>
              <Text tone="secondary" size="small">仍需毛利、时效和投诉数据确认经营质量。</Text>
            </Stack>
          </CardBody>
        </Card>
        <Card>
          <CardHeader trailing={<Pill size="sm" tone="warning">优先止血</Pill>}>加拿大</CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text size="small">货量-13%、票数-31%，同比减少48吨、561票。</Text>
              <Text size="small">6月完成率虽109.6%，只说明当月目标偏低或短期反弹。</Text>
              <Text tone="secondary" size="small">必须做客户流失、价格、时效和服务商逐项归因。</Text>
            </Stack>
          </CardBody>
        </Card>
      </Grid>

      <Grid columns="1.2fr 1fr" gap={16}>
        <Card>
          <CardHeader>压力测试：美国线波动对H1净增量影响</CardHeader>
          <CardBody>
            <BarChart
              categories={pressureCategories}
              series={[{ name: "H1净增量", data: pressureNet, tone: "warning" }]}
              valueSuffix=" 吨"
              showValues
              height={230}
              referenceLines={[{ value: 1478, label: "基准1478", tone: "info" }]}
            />
            <Text tone="secondary" size="small">
              横轴：情景；纵轴：H1净增量（吨）。美国-10%约吞掉465吨（净增的31%）；-20%约吞掉930吨（净增的63%）。
            </Text>
          </CardBody>
        </Card>
        <Callout tone="danger" title="最大经营风险：单一航线依赖">
          美国线几乎贡献全部净增长。若美国线货量下降10%，将减少约465吨，相当于吞掉公司上半年净增量的31%。
          下一步必须继续测算美国Top5/Top10客户和服务商集中度，否则无法判断增长的抗风险能力。
        </Callout>
      </Grid>

      <Divider />

      <H2>三、原因树：哪些已经证实，哪些仍是推测</H2>
      <Grid columns="0.9fr 1.4fr" gap={16}>
        <Card>
          <CardHeader>9条假设的证据等级分布</CardHeader>
          <CardBody>
            <Stack gap={12}>
              <PieChart data={evidencePie} donut size={200} />
              <Text tone="secondary" size="small">
                已证实3条、部分证实2条、高概率1条、待验证3条。约三分之一结论仍需补数验证。
              </Text>
            </Stack>
          </CardBody>
        </Card>
        <Stack gap={10}>
          <Callout tone="success" title="已证实的直接原因">
            票数下降、票均重上升、美国占比提高、加拿大与东南亚货量下降、5–6月票数明显走弱。
          </Callout>
          <Callout tone="warning" title="高概率的业务解释">
            美国大货客户或重货产品增加；澳洲客户结构变重；欧洲客户覆盖与单票重量同时改善。
          </Callout>
          <Callout tone="danger" title="不能直接下结论的事项">
            中小客户流失、合并发运、利润改善、服务质量变好、新商带来全部增量——均需要补充数据验证。
          </Callout>
        </Stack>
      </Grid>

      <Table
        headers={["原因假设", "证据等级", "当前证据", "下一步验证"]}
        rows={evidenceRows}
        rowTone={["success", "success", "success", "info", "warning", "warning", "warning", "warning", "warning"]}
        striped
      />

      <Divider />

      <H2>四、数据可信度审计</H2>
      <Callout tone="danger" title="当前源表不能直接作为唯一管理口径">
        关键指标存在多套数字。建议汇报前先形成一张“唯一口径对账表”，否则不同页面会得出不同的服务商数量、增量贡献和占比。
      </Callout>
      <Table
        headers={["指标", "发现的问题", "影响", "建议修复"]}
        rows={dataAuditRows}
        rowTone={["danger", "danger", "danger", "warning", "warning", "danger", "warning"]}
        striped
      />

      <Divider />

      <H2>五、下半年目标：四种情景而不是单点预测</H2>
      <Grid columns="1.1fr 1fr" gap={16}>
        <Card>
          <CardHeader>2026全年货量情景（吨）</CardHeader>
          <CardBody>
            <BarChart
              categories={["保守", "季节性", "年度目标", "冲刺"]}
              series={[{ name: "全年货量", data: [11828, 13699, 14386, 14914], tone: "info" }]}
              valueSuffix=" 吨"
              referenceLines={[{ value: 14386, label: "年度目标", tone: "warning" }]}
              showValues
              height={250}
            />
            <Text tone="secondary" size="small">
              横轴：预测情景；纵轴：全年货量（吨）。季节性情景使用2025年H2/H1比例1.316推算。
            </Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>相对年度目标的缺口（吨）</CardHeader>
          <CardBody>
            <BarChart
              categories={["保守", "季节性", "年度目标", "冲刺"]}
              series={[{ name: "目标差额", data: [-2558, -687, 0, 528] }]}
              valueSuffix=" 吨"
              showValues
              height={250}
            />
            <Text tone="secondary" size="small">
              横轴：情景；纵轴：相对14,386吨目标的差额。季节性情景仍差约687吨，不能靠自然旺季自动达标。
            </Text>
          </CardBody>
        </Card>
      </Grid>

      <Grid columns={3} gap={12}>
        <Stat value="8,472吨" label="H2必须完成" tone="warning" />
        <Stat value="1,412吨/月" label="H2平均月目标" tone="warning" />
        <Stat value="+45.1%" label="H2需同比2025增长" tone="danger" />
      </Grid>
      <Callout tone="info" title="判断">
        仅复制去年季节性，全年大约完成95%，仍差约687吨。目标不是自然旺季即可完成，必须有明确的客户、航线和运力增量项目。
      </Callout>

      <Table
        headers={["情景", "H2货量", "全年货量", "完成率", "目标差额", "含义"]}
        rows={scenarioRows}
        rowTone={["danger", "warning", "success", "info"]}
        columnAlign={["left", "right", "right", "right", "right", "left"]}
      />

      <H3>按2025旺季节奏分配8,472吨总目标</H3>
      <BarChart
        categories={h2Months}
        series={[{ name: "月度目标", data: h2MonthlyTotal, tone: "warning" }]}
        valueSuffix=" 吨"
        showValues
        height={220}
        referenceLines={[{ value: 1412, label: "平均1412", tone: "info" }]}
      />
      <Text tone="secondary" size="small">
        横轴：月份；纵轴：目标货量（吨）。先按2025 H2季节权重拆月，再按2026 H1航线占比拆到国家。12月峰值约1,721吨。
      </Text>

      <H3>H2月度吨数目标 × 国家/航线（基准情景）</H3>
      <Callout tone="info" title="拆分方法">
        月度总量按2025旺季节奏；各国份额按2026 H1航线货量占比（美国78.5%、欧洲8.9%、加拿大5.4%等）。这是管理跟踪基准，不是最终销售承诺——若要降集中度，看下方多元化情景。
      </Callout>

      <Card>
        <CardHeader>7–12月各国堆叠目标（吨）</CardHeader>
        <CardBody>
          <BarChart
            categories={h2Months}
            series={[
              { name: "美国", data: h2ByLane.us, tone: "warning" },
              { name: "欧洲", data: h2ByLane.eu, tone: "success" },
              { name: "加拿大", data: h2ByLane.ca, tone: "danger" },
              { name: "中东", data: h2ByLane.me, tone: "info" },
              { name: "澳洲", data: h2ByLane.au },
              { name: "东南亚", data: h2ByLane.sea },
              { name: "其他", data: h2ByLane.other, tone: "neutral" },
            ]}
            stacked
            valueSuffix=" 吨"
            height={280}
          />
          <Text tone="secondary" size="small">
            横轴：月份；纵轴：目标货量（吨）。堆叠后每月合计等于月度总目标。美国仍占约78.5%，集中风险在目标层被固化。
          </Text>
        </CardBody>
      </Card>

      <Table
        headers={["月份", "美国", "欧洲", "加拿大", "中东", "澳洲", "东南亚", "其他", "月合计"]}
        rows={h2MonthLaneRows}
        columnAlign={["left", "right", "right", "right", "right", "right", "right", "right", "right"]}
        striped
        rowTone={[undefined, undefined, undefined, undefined, undefined, undefined, "warning"]}
      />

      <Grid columns={2} gap={16}>
        <Card>
          <CardHeader>各国H2合计目标（吨）</CardHeader>
          <CardBody>
            <BarChart
              categories={["美国", "欧洲", "加拿大", "中东", "澳洲", "东南亚", "其他"]}
              series={[{ name: "H2目标", data: [6650, 758, 454, 204, 160, 142, 104], tone: "warning" }]}
              valueSuffix=" 吨"
              horizontal
              showValues
              height={260}
            />
            <Text tone="secondary" size="small">
              横轴：H2目标吨数；纵轴：国家。美国6,650吨，月均约1,108吨。
            </Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>多元化情景：美国降至70%份额</CardHeader>
          <CardBody>
            <BarChart
              categories={h2Months}
              series={[
                { name: "美国70%", data: h2ByLaneDiversified.us, tone: "warning" },
                { name: "欧洲12%", data: h2ByLaneDiversified.eu, tone: "success" },
                { name: "加拿大8%", data: h2ByLaneDiversified.ca, tone: "danger" },
                { name: "其他10%", data: h2ByLaneDiversified.rest, tone: "info" },
              ]}
              stacked
              valueSuffix=" 吨"
              height={260}
            />
            <Text tone="secondary" size="small">
              相对基准情景：美国少约722吨，欧洲多约259吨，加拿大多约224吨。适合作为降集中度的管理目标，需对应客户与运力项目。
            </Text>
          </CardBody>
        </Card>
      </Grid>

      <Table
        headers={["国家", "H1占比", "H2目标吨", "H2占比", "月均吨", "管理含义"]}
        rows={h2LaneTotalRows}
        columnAlign={["left", "right", "right", "right", "right", "left"]}
        rowTone={["warning", "success", "danger", "info", "neutral", "danger", "neutral"]}
        striped
      />

      <H3>产品侧月度目标（现有口径：整柜 / 美国LTL）</H3>
      <Callout tone="warning" title="产品吨数尚未可拆">
        当前缺少空派/海派/FBA/普货等产品吨数结构，无法把8,472吨完整拆到产品。下方仅按PPT既有目标，把整柜108柜、美国LTL 266票按同季节权重拆到各月；补产品标签后可升级为“月×国家×产品”三维目标。
      </Callout>
      <Grid columns={2} gap={16}>
        <Card>
          <CardHeader>整柜DDP月度目标（柜）</CardHeader>
          <CardBody>
            <BarChart
              categories={h2Months}
              series={[{ name: "整柜目标", data: h2CabinetMonthly, tone: "info" }]}
              valueSuffix=" 柜"
              showValues
              height={220}
            />
            <Text tone="secondary" size="small">
              H2合计108柜，月均18柜；9月20柜、12月22柜为高峰。横轴：月份；纵轴：柜量。
            </Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>美国LTL月度目标（票）</CardHeader>
          <CardBody>
            <BarChart
              categories={h2Months}
              series={[{ name: "LTL目标", data: h2LtlMonthly, tone: "warning" }]}
              valueSuffix=" 票"
              showValues
              height={220}
            />
            <Text tone="secondary" size="small">
              H2合计266票，月均44票；9月49票、12月54票为高峰。横轴：月份；纵轴：票数。
            </Text>
          </CardBody>
        </Card>
      </Grid>
      <Table
        headers={["月份", "7月", "8月", "9月", "10月", "11月", "12月", "H2合计"]}
        rows={[
          ["整柜DDP(柜)", "16", "17", "20", "14", "19", "22", "108"],
          ["美国LTL(票)", "38", "43", "49", "35", "47", "54", "266"],
          ["全司货量(吨)", "1,232", "1,363", "1,551", "1,118", "1,487", "1,721", "8,472"],
          ["其中美国(吨)", "968", "1,069", "1,218", "877", "1,167", "1,351", "6,650"],
        ]}
        columnAlign={["left", "right", "right", "right", "right", "right", "right", "right"]}
        striped
      />

      <Divider />

      <H2>六、要真正剖析原因，还需补什么数据</H2>
      <Table
        headers={["数据模块", "最少字段", "能回答的问题", "优先级"]}
        rows={requiredDataRows}
        rowTone={["danger", "danger", "danger", "danger", "warning", "warning", "info"]}
        striped
      />

      <H3>补数后的深度分析地图</H3>
      <Grid columns={2} gap={12}>
        <Card>
          <CardHeader>客户增减桥接</CardHeader>
          <CardBody>
            <Text size="small">把1,478吨增长拆成：新客户、老客户增长、老客户下降、流失客户、复活客户，直接解释增量来源。</Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>票重分布而非平均值</CardHeader>
          <CardBody>
            <Text size="small">按0–50、50–100、100–300、300–500、500kg以上分桶，判断是整体变重还是少数超大票拉高均值。</Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>利润桥接</CardHeader>
          <CardBody>
            <Text size="small">拆收入、成本、元/kg毛利、单票毛利和赔付，判断大货增长是否牺牲价格或毛利。</Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>销售漏斗归因</CardHeader>
          <CardBody>
            <Text size="small">按航线和销售分析询盘→报价→成交→复购，定位票数下降是线索不足、报价失败还是复购下滑。</Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>服务商投入产出</CardHeader>
          <CardBody>
            <Text size="small">评价每个新商的激活周期、吨票、毛利、时效和投诉，形成扩量、整改、淘汰名单。</Text>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>集中度与压力测试</CardHeader>
          <CardBody>
            <Text size="small">计算Top5/Top10客户、航线和服务商集中度，并模拟关键客户流失10%/20%对全年目标的影响。</Text>
          </CardBody>
        </Card>
      </Grid>

      <Divider />

      <H2>七、当前最值得立即验证的五个问题</H2>
      <Stack gap={8}>
        <Row gap={8} align="center"><Pill active size="sm">1</Pill><Text size="small">美国新增1,461吨究竟来自哪些客户、产品和服务商？是否可复制到H2？</Text></Row>
        <Row gap={8} align="center"><Pill active size="sm">2</Pill><Text size="small">5–6月减少的2,630票来自客户流失、发运降频，还是合并成大票？</Text></Row>
        <Row gap={8} align="center"><Pill active size="sm">3</Pill><Text size="small">加拿大减少561票的Top流失客户是谁？价格、时效、销售跟进还是服务商问题？</Text></Row>
        <Row gap={8} align="center"><Pill active size="sm">4</Pill><Text size="small">大货增长后的元/kg毛利和现金占用是否优于去年？</Text></Row>
        <Row gap={8} align="center"><Pill active size="sm">5</Pill><Text size="small">H2额外需要的687吨（相对季节性预测）由哪些已确认项目承担？</Text></Row>
      </Stack>

      <Callout tone="neutral" title="口径说明">
        公司级数据来自“货量总数据”；航线级数据来自“基础货量数据”和明细表补齐。源文件存在服务商和部分历史票数口径冲突，因此所有因果结论均按证据等级呈现。
      </Callout>
    </Stack>
  );
}
