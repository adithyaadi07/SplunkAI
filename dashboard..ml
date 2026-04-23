<form version="1.1" theme="light">
  <label>ALM Host Event Threshold Monitor</label>
  <description>Red = below threshold, Yellow = within 10% of threshold, Green = healthy. XML hosts: Green = exactly 1 event received.</description>

  <fieldset submitButton="false" autoRun="true">
    <input type="time" token="time_range" searchWhenChanged="true">
      <label>Time Range</label>
      <default>
        <earliest>-24h@h</earliest>
        <latest>now</latest>
      </default>
    </input>
  </fieldset>

  <!-- ═══════════════════════════════════════════════
       ROW 1 — SCORECARDS: ps_su_execution_rtc + ps_su_nox3
  ═══════════════════════════════════════════════════ -->
  <row>

    <!-- pssu_execution_rtc | threshold 500000 | warning zone 450000–500000 -->
    <panel>
      <title>pssu_execution_rtc — threshold: 500,000</title>
      <single>
        <search>
          <query>
index="ps_su_execution_rtc" host="pssu_execution_rtc"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0xF8BE34","0x53A051"]</option>
        <option name="rangeValues">[450000,500000]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

    <!-- pssu_nox3_rtc | threshold 70000 | warning zone 63000–70000 -->
    <panel>
      <title>pssu_nox3_rtc — threshold: 70,000</title>
      <single>
        <search>
          <query>
index="ps_su_nox3" host="pssu_nox3_rtc"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0xF8BE34","0x53A051"]</option>
        <option name="rangeValues">[63000,70000]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

    <!-- pssu_nox3_am | threshold 2200 | warning zone 1980–2200 -->
    <panel>
      <title>pssu_nox3_am — threshold: 2,200</title>
      <single>
        <search>
          <query>
index="ps_su_nox3" host="pssu_nox3_am"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0xF8BE34","0x53A051"]</option>
        <option name="rangeValues">[1980,2200]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

    <!-- pssu_nox3_xml | threshold 1 | binary: 0 or >1 = red, exactly 1 = green -->
    <panel>
      <title>pssu_nox3_xml — threshold: 1 (exactly 1 event = green)</title>
      <single>
        <search>
          <query>
index="ps_su_nox3" host="pssu_nox3_xml"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0x53A051","0xDC4E41"]</option>
        <option name="rangeValues">[1,2]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

  </row>

  <!-- ═══════════════════════════════════════════════
       ROW 2 — SCORECARDS: ps_su_nox3_si
  ═══════════════════════════════════════════════════ -->
  <row>

    <!-- pssu_nox3_si_rm | threshold 210000 | warning zone 189000–210000 -->
    <panel>
      <title>pssu_nox3_si_rm — threshold: 210,000</title>
      <single>
        <search>
          <query>
index="ps_su_nox3_si" host="pssu_nox3_si_rm"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0xF8BE34","0x53A051"]</option>
        <option name="rangeValues">[189000,210000]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

    <!-- pssu_nox3_si_qm | threshold 160000 | warning zone 144000–160000 -->
    <panel>
      <title>pssu_nox3_si_qm — threshold: 160,000</title>
      <single>
        <search>
          <query>
index="ps_su_nox3_si" host="pssu_nox3_si_qm"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0xF8BE34","0x53A051"]</option>
        <option name="rangeValues">[144000,160000]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

    <!-- pssu_nox3_si_rmm | threshold 10000 | warning zone 9000–10000 -->
    <panel>
      <title>pssu_nox3_si_rmm — threshold: 10,000</title>
      <single>
        <search>
          <query>
index="ps_su_nox3_si" host="pssu_nox3_si_rmm"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0xF8BE34","0x53A051"]</option>
        <option name="rangeValues">[9000,10000]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

    <!-- pssu_nox3_si_xml | threshold 1 | binary: 0 or >1 = red, exactly 1 = green -->
    <panel>
      <title>pssu_nox3_si_xml — threshold: 1 (exactly 1 event = green)</title>
      <single>
        <search>
          <query>
index="ps_su_nox3_si" host="pssu_nox3_si_xml"
| stats count AS event_count
| eval event_count = if(isnull(event_count), 0, event_count)
| fields event_count
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="field">event_count</option>
        <option name="colorBy">value</option>
        <option name="colorMode">block</option>
        <option name="numberPrecision">0</option>
        <option name="useColors">true</option>
        <option name="rangeColors">["0xDC4E41","0x53A051","0xDC4E41"]</option>
        <option name="rangeValues">[1,2]</option>
        <option name="drilldown">none</option>
      </single>
    </panel>

  </row>

  <!-- ═══════════════════════════════════════════════
       ROW 3 — CONSOLIDATED TABLE: ALL HOSTS vs THRESHOLDS
  ═══════════════════════════════════════════════════ -->
  <row>
    <panel>
      <title>All hosts — event count vs threshold (consolidated view)</title>
      <table>
        <search>
          <query>
index IN ("ps_su_nox3_si","ps_su_nox3","ps_su_execution_rtc")
| stats count AS event_count BY index host
| eval threshold = case(
    host="pssu_execution_rtc",   500000,
    host="pssu_nox3_rtc",        70000,
    host="pssu_nox3_am",         2200,
    host="pssu_nox3_xml",        1,
    host="pssu_nox3_si_rm",      210000,
    host="pssu_nox3_si_qm",      160000,
    host="pssu_nox3_si_rmm",     10000,
    host="pssu_nox3_si_xml",     1,
    true(), 0)
| eval module = case(
    host="pssu_execution_rtc",   "RTC Execution",
    host="pssu_nox3_rtc",        "RTC",
    host="pssu_nox3_am",         "Asset Manager",
    host="pssu_nox3_xml",        "NOX3 XML",
    host="pssu_nox3_si_rm",      "DNG Requirements (RM)",
    host="pssu_nox3_si_rmm",     "DNG Requirements (RMM)",
    host="pssu_nox3_si_qm",      "RQM Test Management",
    host="pssu_nox3_si_xml",     "NOX3-SI XML",
    true(), "Unknown")
| eval shortfall     = case(
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml") AND event_count != 1, 1,
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml"), 0,
    event_count &lt; threshold, threshold - event_count,
    true(), 0)
| eval pct_of_target = case(
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml") AND event_count = 1, 100,
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml"), 0,
    true(), round((event_count / threshold) * 100, 1))
| eval status = case(
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml") AND event_count = 1,  "OK",
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml"),                        "BELOW THRESHOLD",
    event_count &lt; threshold * 0.90,                                  "BELOW THRESHOLD",
    event_count &lt; threshold,                                         "WARNING",
    true(),                                                              "OK")
| table index host module event_count threshold shortfall pct_of_target status
| sort index host
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="drilldown">none</option>
        <option name="wrap">true</option>
        <format type="color" field="status">
          <colorPalette type="map">{"OK":"#53A051","WARNING":"#F8BE34","BELOW THRESHOLD":"#DC4E41"}</colorPalette>
        </format>
        <format type="color" field="pct_of_target">
          <colorPalette type="minMidMax" minColor="#DC4E41" midColor="#F8BE34" maxColor="#53A051"/>
          <scale type="minMidMax" minValue="0" midValue="90" maxValue="100"/>
        </format>
        <format type="color" field="shortfall">
          <colorPalette type="minMidMax" minColor="#53A051" midColor="#F8BE34" maxColor="#DC4E41"/>
          <scale type="minMidMax" minValue="0" midValue="5000" maxValue="50000"/>
        </format>
      </table>
    </panel>
  </row>

  <!-- ═══════════════════════════════════════════════
       ROW 4 — BAR CHARTS
  ═══════════════════════════════════════════════════ -->
  <row>
    <panel>
      <title>Event count vs threshold — bar comparison per host</title>
      <chart>
        <search>
          <query>
index IN ("ps_su_nox3_si","ps_su_nox3","ps_su_execution_rtc")
| stats count AS event_count BY host
| eval threshold = case(
    host="pssu_execution_rtc",   500000,
    host="pssu_nox3_rtc",        70000,
    host="pssu_nox3_am",         2200,
    host="pssu_nox3_xml",        1,
    host="pssu_nox3_si_rm",      210000,
    host="pssu_nox3_si_qm",      160000,
    host="pssu_nox3_si_rmm",     10000,
    host="pssu_nox3_si_xml",     1,
    true(), 0)
| table host event_count threshold
| sort host
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="charting.chart">bar</option>
        <option name="charting.axisTitleX.text">Host</option>
        <option name="charting.axisTitleY.text">Event Count</option>
        <option name="charting.legend.placement">bottom</option>
        <option name="charting.chart.barSpacing">2</option>
        <option name="charting.chart.overlayFields">threshold</option>
        <option name="charting.fieldColors">{"event_count":"0x3B8BD4","threshold":"0xDC4E41"}</option>
        <option name="drilldown">none</option>
      </chart>
    </panel>
    <panel>
      <title>% of threshold achieved per host</title>
      <chart>
        <search>
          <query>
index IN ("ps_su_nox3_si","ps_su_nox3","ps_su_execution_rtc")
| stats count AS event_count BY host
| eval threshold = case(
    host="pssu_execution_rtc",   500000,
    host="pssu_nox3_rtc",        70000,
    host="pssu_nox3_am",         2200,
    host="pssu_nox3_xml",        1,
    host="pssu_nox3_si_rm",      210000,
    host="pssu_nox3_si_qm",      160000,
    host="pssu_nox3_si_rmm",     10000,
    host="pssu_nox3_si_xml",     1,
    true(), 0)
| eval pct_of_target = round((event_count / threshold) * 100, 1)
| table host pct_of_target
| sort host
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="charting.chart">bar</option>
        <option name="charting.axisTitleX.text">Host</option>
        <option name="charting.axisTitleY.text">% of Threshold</option>
        <option name="charting.legend.placement">none</option>
        <option name="charting.fieldColors">{"pct_of_target":"0x3B8BD4"}</option>
        <option name="charting.chart.showDataLabels">all</option>
        <option name="drilldown">none</option>
      </chart>
    </panel>
  </row>

  <!-- ═══════════════════════════════════════════════
       ROW 5 — 7-DAY TRENDS
  ═══════════════════════════════════════════════════ -->
  <row>
    <panel>
      <title>7-day trend — ps_su_execution_rtc (threshold: 500,000)</title>
      <chart>
        <search>
          <query>
index="ps_su_execution_rtc" host="pssu_execution_rtc"
| timechart span=1d count AS event_count
| eval threshold = 500000
          </query>
          <earliest>-7d@d</earliest>
          <latest>now</latest>
        </search>
        <option name="charting.chart">line</option>
        <option name="charting.axisTitleY.text">Events</option>
        <option name="charting.chart.nullValueMode">zero</option>
        <option name="charting.fieldColors">{"event_count":"0x3B8BD4","threshold":"0xDC4E41"}</option>
        <option name="charting.chart.overlayFields">threshold</option>
        <option name="charting.legend.placement">bottom</option>
        <option name="drilldown">none</option>
      </chart>
    </panel>
    <panel>
      <title>7-day trend — ps_su_nox3 hosts</title>
      <chart>
        <search>
          <query>
index="ps_su_nox3"
| timechart span=1d count BY host
          </query>
          <earliest>-7d@d</earliest>
          <latest>now</latest>
        </search>
        <option name="charting.chart">line</option>
        <option name="charting.axisTitleY.text">Events</option>
        <option name="charting.chart.nullValueMode">zero</option>
        <option name="charting.legend.placement">bottom</option>
        <option name="drilldown">none</option>
      </chart>
    </panel>
  </row>

  <row>
    <panel>
      <title>7-day trend — ps_su_nox3_si hosts</title>
      <chart>
        <search>
          <query>
index="ps_su_nox3_si"
| timechart span=1d count BY host
          </query>
          <earliest>-7d@d</earliest>
          <latest>now</latest>
        </search>
        <option name="charting.chart">line</option>
        <option name="charting.axisTitleY.text">Events</option>
        <option name="charting.chart.nullValueMode">zero</option>
        <option name="charting.legend.placement">bottom</option>
        <option name="drilldown">none</option>
      </chart>
    </panel>
  </row>

  <!-- ═══════════════════════════════════════════════
       ROW 6 — ACTIVE VIOLATIONS ONLY
  ═══════════════════════════════════════════════════ -->
  <row>
    <panel>
      <title>Active violations — hosts currently below threshold</title>
      <table>
        <search>
          <query>
index IN ("ps_su_nox3_si","ps_su_nox3","ps_su_execution_rtc")
| stats count AS event_count BY index host
| eval threshold = case(
    host="pssu_execution_rtc",   500000,
    host="pssu_nox3_rtc",        70000,
    host="pssu_nox3_am",         2200,
    host="pssu_nox3_xml",        1,
    host="pssu_nox3_si_rm",      210000,
    host="pssu_nox3_si_qm",      160000,
    host="pssu_nox3_si_rmm",     10000,
    host="pssu_nox3_si_xml",     1,
    true(), 0)
| eval module = case(
    host="pssu_execution_rtc",   "RTC Execution",
    host="pssu_nox3_rtc",        "RTC",
    host="pssu_nox3_am",         "Asset Manager",
    host="pssu_nox3_xml",        "NOX3 XML",
    host="pssu_nox3_si_rm",      "DNG Requirements (RM)",
    host="pssu_nox3_si_rmm",     "DNG Requirements (RMM)",
    host="pssu_nox3_si_qm",      "RQM Test Management",
    host="pssu_nox3_si_xml",     "NOX3-SI XML",
    true(), "Unknown")
| eval shortfall     = case(
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml") AND event_count != 1, 1,
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml"), 0,
    event_count &lt; threshold, threshold - event_count,
    true(), 0)
| eval pct_of_target = case(
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml") AND event_count = 1, 100,
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml"), 0,
    true(), round((event_count / threshold) * 100, 1))
| eval status = case(
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml") AND event_count = 1,  "OK",
    host IN ("pssu_nox3_xml","pssu_nox3_si_xml"),                        "BELOW THRESHOLD",
    event_count &lt; threshold * 0.90,                                  "BELOW THRESHOLD",
    event_count &lt; threshold,                                         "WARNING",
    true(),                                                              "OK")
| where status IN ("BELOW THRESHOLD","WARNING")
| table index host module event_count threshold shortfall pct_of_target status
| sort status host
          </query>
          <earliest>$time_range.earliest$</earliest>
          <latest>$time_range.latest$</latest>
        </search>
        <option name="drilldown">none</option>
        <option name="wrap">true</option>
        <format type="color" field="status">
          <colorPalette type="map">{"WARNING":"#F8BE34","BELOW THRESHOLD":"#DC4E41"}</colorPalette>
        </format>
        <format type="color" field="pct_of_target">
          <colorPalette type="minMidMax" minColor="#DC4E41" midColor="#F8BE34" maxColor="#53A051"/>
          <scale type="minMidMax" minValue="0" midValue="90" maxValue="100"/>
        </format>
        <format type="color" field="shortfall">
          <colorPalette type="minMidMax" minColor="#53A051" midColor="#F8BE34" maxColor="#DC4E41"/>
          <scale type="minMidMax" minValue="0" midValue="5000" maxValue="50000"/>
        </format>
      </table>
    </panel>
  </row>

</form>