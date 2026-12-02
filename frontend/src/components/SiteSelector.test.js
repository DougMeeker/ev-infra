import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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

  test('auto-focuses a searchable selector after loading supplied sites', async () => {
    render(
      <SiteSelector
        autoFocus
        siteOptions={[{ id: 1, name: 'Alpha' }]}
        variant="searchable"
        placeholder="Search site..."
      />
    );

    const input = await screen.findByPlaceholderText('Search site...');
    expect(input).toHaveFocus();
  });

  test('opens the searchable list above the input when space below is limited', async () => {
    const originalInnerHeight = window.innerHeight;
    window.innerHeight = 768;
    const rectSpy = jest.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
      top: 700,
      bottom: 740,
      left: 10,
      right: 210,
      width: 200,
      height: 40,
      x: 10,
      y: 700,
      toJSON: () => ({}),
    });

    render(
      <SiteSelector
        siteOptions={[{ id: 1, name: 'Alpha' }, { id: 2, name: 'Beta' }]}
        variant="searchable"
        placeholder="Search site..."
      />
    );
    const input = await screen.findByPlaceholderText('Search site...');
    fireEvent.focus(input);

    const popup = input.parentElement.lastElementChild;
    expect(popup).toHaveStyle({ bottom: '70px', maxHeight: '300px' });
    expect(popup).not.toHaveStyle({ top: '742px' });

    rectSpy.mockRestore();
    window.innerHeight = originalInnerHeight;
  });
});
