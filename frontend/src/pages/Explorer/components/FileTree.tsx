import React, { useState, useEffect } from 'react';
import { clsx } from 'clsx';
import { Folder, ChevronRight, ChevronDown, FileImage, CheckCircle2, CloudOff, Hourglass } from 'lucide-react';
import { TreeNode, Capture } from '../types';
import { getFileName } from '../utils';
import { useT } from '../../../i18n/useT';

interface FileTreeProps {
  node: TreeNode;
  level?: number;
  currentPath?: string;
  currentRawPath?: string;
  onSelect: (item: Capture, multi: boolean, range: boolean) => void;
  selectedItems: Capture[];
  onContextMenu: (e: React.MouseEvent, item: Capture | { isFolder: boolean, path: string, name: string }) => void;
  selectionMode: boolean;
}

export const FileTree: React.FC<FileTreeProps> = ({ 
    node, level = 0, currentPath = "", currentRawPath = "", onSelect, selectedItems, onContextMenu, selectionMode 
}) => {
    const t = useT();
    const [expanded, setExpanded] = useState(false);
    
    useEffect(() => {
        if (level < 2) setExpanded(true);
    }, [level]);

    const hasChildren = node.children.length > 0;
    const hasFiles = node.files.length > 0;
    const kind = (node.rawName || node.name).toLowerCase();

    let myPath = currentPath;
    let myRawPath = currentRawPath;

    if (node.name !== "Root") {
        myPath = currentPath ? `${currentPath}/${node.name}` : node.name;
        const rawPart = node.rawName || node.name;
        myRawPath = currentRawPath ? `${currentRawPath}/${rawPart}` : rawPart;
    }

    if (level === 0 && node.name === "Root") {
        return (
            <div className="space-y-1">
                {node.children.map((child) => (
                    <FileTree 
                        key={child.name} 
                        node={child} 
                        level={level + 1} 
                        currentPath={myPath} 
                        currentRawPath={myRawPath}
                        onSelect={onSelect} 
                        selectedItems={selectedItems} 
                        onContextMenu={onContextMenu} 
                        selectionMode={selectionMode} 
                    />
                ))}
            </div>
        );
    }

    return (
        <div className="select-none">
            <div 
                className="flex items-center gap-2 p-1.5 rounded-lg cursor-pointer hover:bg-gray-100 transition-colors text-sm text-gray-700 group"
                style={{ paddingLeft: `${level * 12}px` }}
                onClick={() => setExpanded(!expanded)}
                onContextMenu={(e) => {
                    e.preventDefault();
                    onContextMenu(e, { isFolder: true, path: myRawPath, name: node.name });
                }}
            >
                {(hasChildren || hasFiles) ? (
                    expanded ? <ChevronDown size={14} className="text-gray-400"/> : <ChevronRight size={14} className="text-gray-400"/>
                ) : <span className="w-[14px]"/>}
                
                <Folder size={16} className={clsx(
                    "fill-current", 
                    kind.startsWith('manual') ? "text-blue-500" :
                    kind.startsWith('auto') ? "text-orange-500" :
                    kind.startsWith('sanggah') ? "text-yellow-600" :
                    kind.startsWith('baggage') ? "text-cyan-500" :
                    "text-yellow-500 opacity-80"
                )} />
                
                <span className="font-medium">{node.labelKey ? t(node.labelKey) : node.name}</span>
                <span className="text-xs text-gray-400 ml-auto">{node.files.length > 0 ? node.files.length : ""}</span>
            </div>

            {expanded && (
                <div>
                    {node.children.map((child) => (
                        <FileTree 
                            key={child.name} 
                            node={child} 
                            level={level + 1} 
                            currentPath={myPath} 
                            currentRawPath={myRawPath}
                            onSelect={onSelect} 
                            selectedItems={selectedItems} 
                            onContextMenu={onContextMenu} 
                            selectionMode={selectionMode} 
                        />
                    ))}

                    {node.files.map((file, i) => {
                        const isSelected = selectedItems.some(item => item.id === file.id);
                        const label = getFileName(file.image_path, t('common.untitled'));
                        const syncStatus = file.sync_status || 'pending';
                        const duplicateTag = file.duplicate_tag;

                        return (
                            <div key={i} 
                                onClick={(e) => { 
                                    e.stopPropagation(); 
                                    onSelect(file, e.ctrlKey || e.metaKey, e.shiftKey); 
                                }}
                                onContextMenu={(e) => onContextMenu(e, file)}
                                className={clsx(
                                    "flex items-center gap-2 p-1.5 rounded-md cursor-pointer text-xs ml-4 border border-transparent truncate group",
                                    isSelected ? "bg-blue-50 text-blue-600 border-blue-100 font-medium" : "text-gray-600 hover:bg-gray-50"
                                )}
                                style={{ paddingLeft: `${(level + 1) * 12}px` }}
                            >
                                {selectionMode && (
                                    <input type="checkbox" checked={isSelected} readOnly className="w-3 h-3 rounded text-blue-600 mr-1" />
                                )}
                                <FileImage size={14}/>
                                <span className="truncate flex-1">{label}</span>

                                {duplicateTag === 'unique' && (
                                    <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase bg-green-100 text-green-700">
                                        {t('explorer.unique')}
                                    </span>
                                )}
                                {duplicateTag === 'dups' && (
                                    <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase bg-amber-100 text-amber-700">
                                        {t('explorer.dups')}
                                    </span>
                                )}
                                
                                <div className="flex-shrink-0 opacity-40 group-hover:opacity-100 transition-opacity">
                                    {syncStatus === 'synced' && <CheckCircle2 size={12} className="text-green-500" />}
                                    {syncStatus === 'pending' && <Hourglass size={12} className="text-gray-400" />}
                                    {syncStatus === 'failed' && <CloudOff size={12} className="text-red-500" />}
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
};
