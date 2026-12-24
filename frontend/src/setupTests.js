import '@testing-library/jest-dom';

// Parts of the browser that jsdom does not have.
HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
HTMLDialogElement.prototype.close = function close() { this.open = false; };
window.scrollTo = () => {};
window.matchMedia = () => ({ matches: false });
Element.prototype.scrollIntoView = () => {};
