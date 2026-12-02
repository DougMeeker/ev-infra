import React from 'react';
import { act, render, screen, fireEvent } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import EquipmentSection from './EquipmentSection';

jest.mock('../api', () => ({
  getEquipment: jest.fn(),
  getEquipmentEnergy: jest.fn(),
  getSites: jest.fn(),
  getTransferSites: jest.fn(),
  listVehicles: jest.fn(),
  transferEquipment: jest.fn(),
}));

import { getEquipment, getEquipmentEnergy, getTransferSites, listVehicles, transferEquipment } from '../api';

const equipment = {
  id: 8,
  equipment_id: 1008,
  mc_code: 'TRK',
  site_id: 1,
  catalog: { description: 'Truck' },
};

const renderLoaded = async () => {
  let result;
  await act(async () => {
    result = render(
      <BrowserRouter>
        <EquipmentSection siteId={1} canEdit />
      </BrowserRouter>
    );
    await Promise.all([
      ...getEquipment.mock.results.map(({ value }) => value),
      ...getEquipmentEnergy.mock.results.map(({ value }) => value),
      ...getTransferSites.mock.results.map(({ value }) => value),
    ]);
  });
  return result;
};

describe('EquipmentSection transfers', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    window.confirm = jest.fn(() => true);
    getEquipment.mockResolvedValue({
      data: { items: [equipment], meta: { total: 1, page: 1, per_page: 25, returned: 1 } },
    });
    getEquipmentEnergy.mockResolvedValue({ data: { period_label: 'Jan 2025 – Dec 2025' } });
    getTransferSites.mockResolvedValue({
      data: [{ id: 1, name: 'Current Site' }, { id: 2, name: 'Other Site' }],
    });
    listVehicles.mockResolvedValue({ data: { items: [{ ...equipment, site_id: 2 }] } });
    transferEquipment.mockResolvedValue({ data: { ...equipment, site_id: 1 } });
  });

  test('removes site-level equipment creation and allows transferring equipment in', async () => {
    await renderLoaded();

    expect(screen.queryByText('Add Equipment')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Transfer In' }));
    const sourceSiteSelector = screen.getByLabelText('From site:');
    fireEvent.focus(sourceSiteSelector);
    fireEvent.click(await screen.findByText('Other Site'));
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Find Equipment' }));
      await listVehicles.mock.results[0].value;
    });

    await screen.findByText(/ID 1008 · MC TRK/);
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Transfer to this site' }));
      await transferEquipment.mock.results[0].value;
      await Promise.all([
        getEquipment.mock.results[1].value,
        getEquipmentEnergy.mock.results[1].value,
      ]);
    });

    expect(transferEquipment).toHaveBeenCalledWith(8, 1);
  });

  test('requires a destination site when transferring equipment out', async () => {
    await renderLoaded();

    fireEvent.click(screen.getByRole('button', { name: 'Transfer out' }));
    const destination = screen.getByLabelText('Transfer to:');
    const confirmButton = screen.getByRole('button', { name: 'Confirm Transfer Out' });
    expect(confirmButton).toBeDisabled();
    expect(transferEquipment).not.toHaveBeenCalled();

    fireEvent.focus(destination);
    fireEvent.click(await screen.findByText('Other Site'));
    await act(async () => {
      fireEvent.click(confirmButton);
      await transferEquipment.mock.results[0].value;
      await Promise.all([
        getEquipment.mock.results[1].value,
        getEquipmentEnergy.mock.results[1].value,
      ]);
    });

    expect(transferEquipment).toHaveBeenCalledWith(8, 2);
  });
});
