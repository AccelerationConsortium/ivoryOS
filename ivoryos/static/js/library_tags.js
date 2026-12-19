// The library's tag editor, opened by the tag button beside a workflow's name.
(function () {
    const modalEl = document.getElementById('tagsModal');
    if (!modalEl) return;

    const editor = document.getElementById('tagEditor');
    const input = document.getElementById('tagInput');
    const workflowName = document.getElementById('tagsModalWorkflow');
    const suggestionsWrap = document.getElementById('tagSuggestionsWrap');
    const suggestions = document.getElementById('tagSuggestions');
    const error = document.getElementById('tagError');
    const saveButton = document.getElementById('saveTagsBtn');
    const libraryTags = JSON.parse(modalEl.dataset.libraryTags || '[]');
    const maxLength = input.maxLength > 0 ? input.maxLength : 40;
    const COLOURS = 6;

    let tags = [];
    let url = null;

    // the same hash as tag_colour() in ivoryos/script/tags.py, so a new tag already has its colour
    function colour(tag) {
        let value = 0;
        for (const char of tag.toLowerCase()) {
            value = (value * 31 + char.codePointAt(0)) % 4294967296;
        }
        return value % COLOURS;
    }

    function has(tag) {
        const lower = tag.toLowerCase();
        return tags.some(other => other.toLowerCase() === lower);
    }

    function showError(message) {
        error.textContent = message;
        error.classList.remove('d-none');
    }

    function hideError() {
        error.classList.add('d-none');
    }

    // adds each comma-separated tag in text; false if one was too long
    function add(text) {
        let ok = true;
        for (const part of text.split(',')) {
            const tag = part.split(/\s+/).filter(Boolean).join(' ');
            if (!tag || has(tag)) continue;
            if (tag.length > maxLength) {
                showError(`A tag can be at most ${maxLength} characters.`);
                ok = false;
                continue;
            }
            tags.push(tag);
        }
        render();
        return ok;
    }

    function chip(tag, element) {
        const node = document.createElement(element);
        node.className = `tag-chip tag-c${colour(tag)}`;
        return node;
    }

    function render() {
        editor.querySelectorAll('.tag-chip').forEach(node => node.remove());
        for (const tag of tags) {
            const node = chip(tag, 'span');
            node.textContent = tag;
            const remove = document.createElement('button');
            remove.type = 'button';
            remove.className = 'tag-chip-remove';
            remove.setAttribute('aria-label', `Remove the tag ${tag}`);
            remove.title = 'Remove';
            remove.innerHTML = '<i class="bi bi-x"></i>';
            remove.addEventListener('click', event => {
                event.stopPropagation();
                tags = tags.filter(other => other !== tag);
                render();
                input.focus();
            });
            node.appendChild(remove);
            editor.insertBefore(node, input);
        }

        suggestions.replaceChildren();
        const unused = libraryTags.filter(tag => !has(tag));
        suggestionsWrap.classList.toggle('d-none', unused.length === 0);
        for (const tag of unused) {
            const node = chip(tag, 'button');
            node.type = 'button';
            node.classList.add('tag-suggestion');
            node.title = `Add ${tag}`;
            node.innerHTML = '<i class="bi bi-plus"></i>';
            node.append(tag);
            node.addEventListener('click', () => {
                add(tag);
                input.focus();
            });
            suggestions.appendChild(node);
        }
    }

    async function save() {
        if (input.value.trim()) {
            const ok = add(input.value);
            input.value = '';
            if (!ok) return;
        }
        hideError();
        saveButton.disabled = true;
        try {
            const response = await fetch(url, {
                method: 'PUT',
                headers: {'Content-Type': 'application/json', 'Accept': 'application/json'},
                body: JSON.stringify({tags}),
            });
            const data = await response.json();
            if (data.success) {
                window.location.reload();
                return;
            }
            showError(data.error || 'The tags could not be saved.');
        } catch (err) {
            showError(`The tags could not be saved: ${err.message}`);
        }
        saveButton.disabled = false;
    }

    document.addEventListener('click', event => {
        const button = event.target.closest('.tag-edit-btn');
        if (!button) return;
        url = button.dataset.tagsUrl;
        tags = JSON.parse(button.dataset.tags || '[]');
        workflowName.textContent = button.dataset.workflow;
        input.value = '';
        hideError();
        saveButton.disabled = false;
        render();
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    });

    modalEl.addEventListener('shown.bs.modal', () => input.focus());
    editor.addEventListener('click', () => input.focus());

    input.addEventListener('keydown', event => {
        if (event.isComposing) return;
        if (event.key === 'Enter') {
            event.preventDefault();
            if (input.value.trim()) {
                add(input.value);
                input.value = '';
            } else {
                save();  // Enter on an empty box saves
            }
        } else if (event.key === 'Backspace' && !input.value && tags.length) {
            tags.pop();
            render();
        }
    });

    // a comma ends a tag, also when pasted or typed on a phone keyboard
    input.addEventListener('input', () => {
        hideError();
        if (!input.value.includes(',')) return;
        const parts = input.value.split(',');
        const rest = parts.pop();
        add(parts.join(','));
        input.value = rest;
    });

    saveButton.addEventListener('click', save);
})();
