import React, { useRef, useEffect, useState, useCallback } from 'react';
import { Stage, Layer, Image as KonvaImage, Rect, Transformer, Group, Text, Line, Circle } from 'react-konva';
import useImage from 'use-image';
import Konva from 'konva';
import { Tool, Annotation } from '../types';
import { LabelPopup } from './LabelPopup';

interface CanvasAreaProps {
  tool: Tool;
  imageUrl: string;
  annotations: Annotation[];
  selectedId: string | null;
  stageScale: number;
  stagePos: { x: number, y: number };
  onUpdateAnnotations: (newAnns: Annotation[]) => void;
  onSelect: (id: string | null) => void;
  onStageChange: (pos: {x: number, y: number}, scale: number) => void;
  onImageLoad: (width: number, height: number) => void;
}

const URLImage = ({ url, onImageLoad }: { url: string, onImageLoad: (img: Konva.Image) => void }) => {
  const [image] = useImage(url);
  const imageRef = useRef<Konva.Image>(null);
  useEffect(() => {
    if (image && imageRef.current) onImageLoad(imageRef.current);
  }, [image]);
  return <KonvaImage image={image} ref={imageRef} />;
};

export const CanvasArea: React.FC<CanvasAreaProps> = ({ 
  tool, imageUrl, annotations, selectedId, stageScale, stagePos,
  onUpdateAnnotations, onSelect, onStageChange, onImageLoad
}) => {
  const stageRef = useRef<Konva.Stage>(null);
  const trRef = useRef<Konva.Transformer>(null);
  const [newAnnotation, setNewAnnotation] = useState<Annotation | null>(null);
  const [containerSize, setSize] = useState({ width: 0, height: 0 });
  const containerRef = useRef<HTMLDivElement>(null);
  
  // State for Label Popup
  const [popup, setPopup] = useState<{ x: number, y: number } | null>(null);
  const [mousePos, setMousePos] = useState({ x: 0, y: 0 });

  // Resize handling
  useEffect(() => {
    const handleResize = () => {
      if (containerRef.current) {
        setSize({
          width: containerRef.current.offsetWidth,
          height: containerRef.current.offsetHeight
        });
      }
    };
    window.addEventListener('resize', handleResize);
    handleResize();
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  // Update Transformer
  useEffect(() => {
    if (trRef.current) {
      const stage = trRef.current.getStage();
      const selectedNode = stage?.findOne('#' + selectedId);
      if (selectedNode) {
        trRef.current.nodes([selectedNode]);
      } else {
        trRef.current.nodes([]);
      }
      trRef.current.getLayer()?.batchDraw();
    }
  }, [selectedId, annotations]);

  const handleMouseDown = (e: Konva.KonvaEventObject<MouseEvent>) => {
    if (tool === 'pan' || popup) return;
    
    const stage = e.target.getStage();
    const pos = stage?.getRelativePointerPosition();
    if (!pos) return;

    if (tool === 'select') {
      const clickedOnEmpty = e.target === stage;
      if (clickedOnEmpty) onSelect(null);
      return;
    }

    if (tool === 'rectangle') {
      const id = `rect-${Date.now()}`;
      setNewAnnotation({
        id, type: 'rectangle', x: pos.x, y: pos.y, width: 0, height: 0, rotation: 0, fill: '#ef4444'
      });
      onSelect(null);
    }

    if (tool === 'pen') {
      if (!newAnnotation) {
        // Start new polygon (using pen tool name)
        setNewAnnotation({
          id: `poly-${Date.now()}`,
          type: 'polygon',
          x: 0, y: 0, width: 0, height: 0, rotation: 0,
          fill: '#ef4444',
          points: [pos.x, pos.y]
        });
      } else {
        // Check if clicking near first point to close
        const [startX, startY] = newAnnotation.points!;
        const dist = Math.sqrt(Math.pow(pos.x - startX, 2) + Math.pow(pos.y - startY, 2));
        
        if (dist < 10 / stageScale && newAnnotation.points!.length >= 6) {
          // Close polygon
          setPopup({ x: e.evt.clientX, y: e.evt.clientY });
        } else {
          // Add point
          setNewAnnotation({
            ...newAnnotation,
            points: [...newAnnotation.points!, pos.x, pos.y]
          });
        }
      }
    }
  };

  const handleMouseMove = (e: Konva.KonvaEventObject<MouseEvent>) => {
    const stage = e.target.getStage();
    const pos = stage?.getRelativePointerPosition();
    if (!pos) return;
    setMousePos(pos);

    if (!newAnnotation || popup) return;

    if (tool === 'rectangle') {
      setNewAnnotation({
        ...newAnnotation,
        width: pos.x - newAnnotation.x,
        height: pos.y - newAnnotation.y
      });
    }
  };

  const handleMouseUp = (e: Konva.KonvaEventObject<MouseEvent>) => {
    if (!newAnnotation || popup) return;

    if (tool === 'rectangle') {
      if (Math.abs(newAnnotation.width) > 5 && Math.abs(newAnnotation.height) > 5) {
        setPopup({ x: e.evt.clientX, y: e.evt.clientY });
      } else {
        setNewAnnotation(null);
      }
    }
    // Pen (Polygon) doesn't finish on mouse up
  };

  const handleDblClick = (e: Konva.KonvaEventObject<MouseEvent>) => {
      if (tool === 'pen' && newAnnotation && newAnnotation.points!.length >= 6) {
          setPopup({ x: e.evt.clientX, y: e.evt.clientY });
      }
  };

  const handleLabelSelect = (label: string, fill: string) => {
    if (newAnnotation) {
      const finalAnn = { ...newAnnotation, label, fill };
      onUpdateAnnotations([...annotations, finalAnn]);
      onSelect(finalAnn.id);
    }
    setNewAnnotation(null);
    setPopup(null);
  };

  const handleWheel = useCallback((e: Konva.KonvaEventObject<WheelEvent>) => {
    e.evt.preventDefault();
    const stage = stageRef.current;
    if (!stage) return;

    const oldScale = stage.scaleX();
    const pointer = stage.getPointerPosition();
    if (!pointer) return;

    const scaleBy = 1.15;
    const newScale = e.evt.deltaY < 0 ? oldScale * scaleBy : oldScale / scaleBy;
    
    if (newScale < 0.05 || newScale > 20) return;

    const mousePointTo = {
      x: (pointer.x - stage.x()) / oldScale,
      y: (pointer.y - stage.y()) / oldScale,
    };

    const newPos = {
      x: pointer.x - mousePointTo.x * newScale,
      y: pointer.y - mousePointTo.y * newScale,
    };

    onStageChange(newPos, newScale);
  }, [onStageChange]);

  return (
    <div className="flex-1 relative bg-[#f0f2f5] overflow-hidden" ref={containerRef}>
      
      {/* Label Selection Popup */}
      {popup && (
        <LabelPopup 
          position={popup} 
          onSelect={handleLabelSelect} 
          onCancel={() => { setNewAnnotation(null); setPopup(null); }} 
        />
      )}

      {containerSize.width > 0 && (
        <Stage
          ref={stageRef}
          width={containerSize.width}
          height={containerSize.height}
          scaleX={stageScale}
          scaleY={stageScale}
          x={stagePos.x}
          y={stagePos.y}
          draggable={tool === 'pan' && !popup}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onDblClick={handleDblClick}
          onWheel={handleWheel}
          onDragEnd={(e) => {
            if (e.target === stageRef.current) {
              onStageChange({ x: e.target.x(), y: e.target.y() }, stageScale);
            }
          }}
          style={{ cursor: popup ? 'default' : tool === 'pan' ? 'grab' : 'crosshair' }}
        >
          <Layer>
            <Group>
              <URLImage 
                url={imageUrl} 
                onImageLoad={(img) => onImageLoad(img.width(), img.height())} 
              />
              
              {annotations.map((ann) => {
                const { id, label, fill, type, x, y, width, height, rotation, points } = ann;
                const isSelected = selectedId === id;
                
                return (
                  <Group key={id}>
                    {type === 'rectangle' ? (
                      <Rect
                        id={id}
                        x={x}
                        y={y}
                        width={width}
                        height={height}
                        rotation={rotation}
                        fill={fill + "22"}
                        stroke={fill}
                        strokeWidth={2 / stageScale}
                        dash={isSelected ? [5, 5] : undefined}
                        draggable={tool === 'select' && !popup}
                        onClick={() => tool === 'select' && onSelect(id)}
                        onMouseEnter={() => { if (tool === 'select') document.body.style.cursor = 'pointer'; }}
                        onMouseLeave={() => { document.body.style.cursor = popup ? 'default' : tool === 'pan' ? 'grab' : 'crosshair'; }}
                        onDragEnd={(e) => {
                          const next = annotations.map(a => 
                            a.id === id ? { ...a, x: e.target.x(), y: e.target.y() } : a
                          );
                          onUpdateAnnotations(next);
                        }}
                        onTransformEnd={(e) => {
                          const node = e.target;
                          const scaleX = node.scaleX();
                          const scaleY = node.scaleY();
                          node.scaleX(1); node.scaleY(1);
                          const next = annotations.map(a => 
                            a.id === id ? { 
                              ...a, 
                              x: node.x(), 
                              y: node.y(), 
                              width: node.width() * scaleX, 
                              height: node.height() * scaleY,
                              rotation: node.rotation()
                            } : a
                          );
                          onUpdateAnnotations(next);
                        }}
                      />
                    ) : (
                      <Line
                        id={id}
                        points={points || []}
                        stroke={fill}
                        strokeWidth={3 / stageScale}
                        fill={fill + "22"}
                        closed={true}
                        tension={0}
                        draggable={tool === 'select' && !popup}
                        onClick={() => tool === 'select' && onSelect(id)}
                        onMouseEnter={() => { if (tool === 'select') document.body.style.cursor = 'pointer'; }}
                        onMouseLeave={() => { document.body.style.cursor = popup ? 'default' : tool === 'pan' ? 'grab' : 'crosshair'; }}
                        onDragEnd={(e) => {
                          const next = annotations.map(a => 
                            a.id === id ? { ...a, points: (e.target as unknown as { points: () => number[] }).points() } : a
                          );
                          onUpdateAnnotations(next);
                        }}
                      />
                    )}
                    
                    {/* Label Tag */}
                    {label && (
                      <Group 
                        x={type === 'rectangle' ? x : (points ? points[0] : 0)} 
                        y={(type === 'rectangle' ? y : (points ? points[1] : 0)) - (20 / stageScale)}
                      >
                        <Rect
                          fill={fill}
                          height={20 / stageScale}
                          width={(label.length * 8 + 15) / stageScale}
                          cornerRadius={2}
                          shadowColor="black"
                          shadowBlur={4 / stageScale}
                          shadowOpacity={0.2}
                        />
                        <Text
                          text={label.replace(/_/g, ' ')}
                          fill="white"
                          fontSize={11 / stageScale}
                          fontStyle="bold"
                          padding={4 / stageScale}
                          listening={false}
                          textTransform="uppercase"
                        />
                      </Group>
                    )}
                  </Group>
                );
              })}

              {/* DRAWING PREVIEW */}
              {newAnnotation && (
                <>
                  {newAnnotation.type === 'rectangle' ? (
                    <Rect 
                      x={newAnnotation.x}
                      y={newAnnotation.y}
                      width={newAnnotation.width}
                      height={newAnnotation.height}
                      stroke="#ef4444" 
                      strokeWidth={2 / stageScale}
                      dash={[5, 5]}
                    />
                  ) : (
                    <Group>
                        {/* Finalized segments */}
                        <Line
                            points={newAnnotation.points || []}
                            stroke="#ef4444"
                            strokeWidth={2 / stageScale}
                        />
                        {/* Active segment following mouse */}
                        {newAnnotation.points && newAnnotation.points.length >= 2 && (
                            <Line
                                points={[
                                    newAnnotation.points[newAnnotation.points.length - 2],
                                    newAnnotation.points[newAnnotation.points.length - 1],
                                    mousePos.x,
                                    mousePos.y
                                ]}
                                stroke="#ef4444"
                                strokeWidth={2 / stageScale}
                                dash={[5, 5]}
                            />
                        )}
                        {/* Point handles */}
                        {newAnnotation.points?.map((p, i) => i % 2 === 0 ? (
                            <Circle 
                                key={i}
                                x={p}
                                y={newAnnotation.points![i+1]}
                                radius={4 / stageScale}
                                fill={i === 0 ? "white" : "#ef4444"}
                                stroke="#ef4444"
                                strokeWidth={1 / stageScale}
                            />
                        ) : null)}
                    </Group>
                  )}
                </>
              )}
            </Group>

            <Transformer 
              ref={trRef} 
              anchorSize={8 / stageScale} 
              borderStrokeWidth={1 / stageScale}
              rotateEnabled={true}
              anchorFill="white"
              anchorStroke={selectedId ? annotations.find(a => a.id === selectedId)?.fill : '#accent'}
              borderStroke="#accent"
            />
          </Layer>
        </Stage>
      )}
    </div>
  );
};
