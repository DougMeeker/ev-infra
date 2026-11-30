import { buildStatusReportCsv } from '../utils/statusReport';

describe('buildStatusReportCsv', () => {
  test('uses step descriptions and includes sites without status', () => {
    const csv = buildStatusReportCsv([
      {
        site_id: 1,
        site_name: 'D01 Shop - Eureka',
        current_step: 2,
        status_date: '2026-11-18T00:00:00',
        status_message: 'Permit issued, 26-N-2540-C-PI',
      },
      {
        site_id: 2,
        site_name: 'D06 MS - Delano',
        current_step: null,
        status_date: null,
        status_message: null,
      },
    ], [
      { step_order: 2, title: 'Permit', description: 'Permit review' },
    ], [
      {
        id: 1,
        address: '100 Main St',
        city: 'Eureka',
        charger_count_project: 4,
      },
      {
        id: 2,
        address: '',
        city: '',
        charger_count_project: 0,
      },
    ]);

    expect(csv).toBe([
      '"Location","Address","City","Chargers in Project","Status","Last updated","Comment"',
      '"D01 Shop - Eureka","100 Main St","Eureka","4","Permit review","11/18/2026","Permit issued, 26-N-2540-C-PI"',
      '"D06 MS - Delano","","","0","Not Started","",""',
    ].join('\r\n'));
  });

  test('escapes CSV quotes and prevents formula cells', () => {
    const csv = buildStatusReportCsv([{
      site_id: 3,
      site_name: '=HYPERLINK("https://example.com")',
      current_step: null,
      status_message: 'Said "ready"',
    }], []);

    expect(csv).toContain('"\'=HYPERLINK(""https://example.com"")"');
    expect(csv).toContain('"Said ""ready"""');
  });
});
