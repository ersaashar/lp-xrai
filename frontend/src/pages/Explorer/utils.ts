import { Capture, TreeNode } from './types';
import type { MessageKey } from '../../i18n';

const FOLDER_LABEL_KEYS: Record<string, MessageKey> = {
    manual: 'explorer.folder.manual',
    auto: 'explorer.folder.auto',
    sanggah: 'explorer.folder.sanggah',
    baggage: 'explorer.folder.baggage',
    'manual-labeled': 'explorer.folder.manualLabeled',
    'auto-labeled': 'explorer.folder.autoLabeled',
    'sanggah-labeled': 'explorer.folder.sanggahLabeled',
};

interface MutableNode {
    name: string;
    rawName?: string;
    labelKey?: MessageKey;
    children: Record<string, MutableNode>;
    files: Capture[];
}

// Backend timestamps are fixed-width "YYYY-MM-DD HH:MM:SS", so plain string
// comparison is chronological. Empty timestamps sort last (oldest).
const compareNewestFirst = (a: string, b: string) => {
    if (a === b) return 0;
    return a < b ? 1 : -1;
};

const createMutableNode = (part: string): MutableNode => ({
    name: part,
    rawName: part,
    labelKey: FOLDER_LABEL_KEYS[part],
    children: {},
    files: [],
});

const finalizeNode = (
    node: MutableNode,
): { tree: TreeNode; newest: string } => {
    const finalizedChildren = Object.values(node.children).map(finalizeNode);
    finalizedChildren.sort(
        (a, b) =>
            compareNewestFirst(a.newest, b.newest) ||
            a.tree.name.localeCompare(b.tree.name, undefined, { numeric: true }),
    );

    const files = [...node.files].sort((a, b) =>
        compareNewestFirst(a.timestamp, b.timestamp),
    );

    let newest = '';
    for (const child of finalizedChildren) {
        if (child.newest > newest) newest = child.newest;
    }
    for (const file of files) {
        if (file.timestamp > newest) newest = file.timestamp;
    }

    return {
        tree: {
            name: node.name,
            rawName: node.rawName,
            labelKey: node.labelKey,
            children: finalizedChildren.map((child) => child.tree),
            files,
        },
        newest,
    };
};

export const buildTree = (items: Capture[]): TreeNode => {
    const root: MutableNode = { name: 'Root', children: {}, files: [] };

    items.forEach((item) => {
        const fullPath = item.image_path;
        if (typeof fullPath !== 'string' || !fullPath.trim()) {
            return;
        }

        // Normalize slashes and remove any leading/trailing slashes or relative prefixes
        const cleanPath = fullPath.replace(/\\/g, '/').replace(/^\.\//, '').replace(/^\//, '');
        const allParts = cleanPath.split('/');

        // We want to skip the filename (last part)
        const hierarchyParts = allParts.slice(0, -1);

        let current = root;
        for (const part of hierarchyParts) {
            // Skip empty segments or current-dir dots
            if (!part || part === '.') continue;

            current.children[part] ??= createMutableNode(part);
            current = current.children[part];
        }
        current.files.push(item);
    });

    return finalizeNode(root).tree;
};

export const normalizePathSegments = (value: unknown) => {
    if (typeof value !== 'string' || !value.trim()) {
        return '';
    }

    return value
        .replace(/\\/g, '/')
        .split('/')
        .map((segment) => encodeURIComponent(segment))
        .join('/');
};

export const getFileName = (value: unknown, fallback = 'Untitled') => {
    if (typeof value !== 'string' || !value.trim()) {
        return fallback;
    }

    const name = value.split(/[\\/]/).pop();
    return name || fallback;
};

export const formatBytes = (bytes: number) => {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
};
