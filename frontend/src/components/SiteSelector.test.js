import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import SiteSelector from './SiteSelector';

jest.mock('../api', () => ({
  getSites: jest.fn(),
}));

import { getSites } from '../api';

describe('SiteSelector', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    getSites.mockResolvedValue({
      data: [
        { id: 1, name: 'Alpha' },
        { id: 2, name: 'Beta' },
      ],
    });
  });

  test('does not reload sites when excluded IDs are passed in a new array', async () => {
    const renderSelector = (excludedIds) => (
      <SiteSelector excludeSiteIds={excludedIds} />
    );
    const { rerender } = render(renderSelector([1]));

    await screen.findByRole('option', { name: 'Beta' });
    expect(screen.queryByRole('option', { name: 'Alpha' })).not.toBeInTheDocument();

    rerender(renderSelector([1]));
    await waitFor(() => expect(getSites).toHaveBeenCalledTimes(1));

    rerender(renderSelector([2]));
    await screen.findByRole('option', { name: 'Alpha' });
    expect(screen.queryByRole('option', { name: 'Beta' })).not.toBeInTheDocument();
    expect(getSites).toHaveBeenCalledTimes(2);
  });
});
